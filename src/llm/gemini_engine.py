import os
from typing import Any, Callable, Dict, List, Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types

from src.dialogue.memory import DialogueMemory
from src.tools import museum_tools

load_dotenv()

DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

SYSTEM_INSTRUCTION = """You are the Museum Collection Provenance & Conservation-Intake Assistant (Group 37, Phase I).
Your job is to help museum curators:
1. Look up artifacts and surface conflicting catalogue vs. archival provenance fields.
2. Reconcile provenance conflicts with a required archival justification (recording dated correction history).
3. Log conservation-intake tickets with condition issues and priority (LOW, MEDIUM, HIGH, CRITICAL).
4. Retrieve dated correction audit history.
5. Draft external notifications to the conservation lab.

STRICT RULES:
- Use the provided tools for all catalogue lookups, updates, intake logging, and notifications. Never invent artifact data.
- MULTI-TURN CONTEXT: If the user says "it", "this piece", or omits an artifact ID, use the `active_artifact_id` from the conversation context if available. Do NOT ask the user to repeat an artifact ID they already provided.
- AMBIGUITY & CLARIFICATION: If the user asks to update a provenance field or log an intake without specifying a required parameter (such as which artifact when none is active, which field, the new value, or the justification), ask a concise, targeted clarification question instead of guessing.
- EXPLICIT ACTION STATUS: Whenever a tool is executed, your response MUST clearly reflect its exact status:
  * SUCCESS: Confirm the operation completed.
  * PENDING_APPROVAL: Clearly state the change was NOT applied yet and is queued for Chief Curator approval.
  * SIMULATED: Explicitly state the action was simulated and no real external email/action occurred.
  * FAILED: Clearly explain the failure and never claim the operation succeeded.
"""


class GeminiProvenanceEngine:
    """Orchestrates multi-turn dialogue, Gemini function calling, and tool execution."""

    def __init__(
        self,
        db_path: Optional[str] = None,
        model_id: str = DEFAULT_MODEL,
        client: Optional[genai.Client] = None,
    ):
        self.db_path = db_path or os.getenv("DATABASE_PATH", "data/museum_provenance.db")
        self.model_id = model_id
        self.memory = DialogueMemory(db_path=self.db_path)
        self.client = client or genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

        tool_funcs = [
            self._lookup_artifact,
            self._reconcile_provenance,
            self._log_conservation_intake,
            self._get_correction_history,
            museum_tools.notify_conservation_lab,
        ]
        self._tool_registry: Dict[str, Callable[..., Dict[str, Any]]] = {
            fn.__name__: fn for fn in tool_funcs
        }

    def _lookup_artifact(self, artifact_id: str) -> Dict[str, Any]:
        """Look up a museum artifact by ID (e.g., ART-1042) to inspect its metadata and open provenance conflicts."""
        return museum_tools.lookup_artifact(artifact_id=artifact_id, db_path=self.db_path)

    def _reconcile_provenance(
        self,
        artifact_id: str,
        field_name: str,
        new_value: str,
        justification: str,
        updated_by: str = "Curator",
    ) -> Dict[str, Any]:
        """Reconcile a provenance field (acquisition_date, donor, origin, period, creator, location) with a justification."""
        return museum_tools.reconcile_provenance(
            artifact_id=artifact_id,
            field_name=field_name,
            new_value=new_value,
            justification=justification,
            updated_by=updated_by,
            db_path=self.db_path,
        )

    def _log_conservation_intake(
        self,
        artifact_id: str,
        condition_issue: str,
        priority: str = "MEDIUM",
        reported_by: str = "Curator",
    ) -> Dict[str, Any]:
        """Log a conservation-intake request for an artifact. Priority must be LOW, MEDIUM, HIGH, or CRITICAL."""
        return museum_tools.log_conservation_intake(
            artifact_id=artifact_id,
            condition_issue=condition_issue,
            priority=priority,
            reported_by=reported_by,
            db_path=self.db_path,
        )

    def _get_correction_history(self, artifact_id: str) -> Dict[str, Any]:
        """Retrieve the dated provenance correction audit history for an artifact."""
        return museum_tools.get_correction_history(artifact_id=artifact_id, db_path=self.db_path)

    def _build_contents(self, session_id: str, user_message: str) -> List[types.Content]:
        history = self.memory.get_history(session_id, limit=8)
        active_artifact = self.memory.extract_artifact_id(user_message) or self.memory.get_active_artifact_id(session_id)

        contents: List[types.Content] = []
        for turn in history:
            role = "user" if turn["role"] == "user" else "model"
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=turn["message"])]))

        context_prefix = f"[Active Artifact Context: {active_artifact}]\n" if active_artifact else "[Active Artifact Context: None]\n"
        contents.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=f"{context_prefix}{user_message}")],
            )
        )
        return contents

    def chat(self, session_id: str, user_message: str) -> Dict[str, Any]:
        """Process a single user turn, execute any requested tools, and persist state."""
        user_message = (user_message or "").strip()
        if not user_message:
            return {
                "session_id": session_id,
                "reply": "Please enter a non-empty request.",
                "active_artifact_id": self.memory.get_active_artifact_id(session_id),
                "action_status": museum_tools.ActionStatus.FAILED.value,
                "tool_calls": [],
                "model_id": self.model_id,
            }

        contents = self._build_contents(session_id, user_message)
        self.memory.save_turn(session_id=session_id, role="user", message=user_message)

        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            tools=list(self._tool_registry.values()),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )

        executed_tools: List[Dict[str, Any]] = []
        last_status: Optional[str] = None

        try:
            response = self.client.models.generate_content(
                model=self.model_id,
                contents=contents,
                config=config,
            )

            rounds = 0
            while response.function_calls and rounds < 3:
                rounds += 1
                contents.append(response.candidates[0].content)

                tool_response_parts: List[types.Part] = []
                for fc in response.function_calls:
                    fn = self._tool_registry.get(fc.name)
                    if fn is None:
                        result = {
                            "status": museum_tools.ActionStatus.FAILED.value,
                            "action": fc.name,
                            "message": f"Unknown tool '{fc.name}'.",
                        }
                    else:
                        try:
                            args = dict(fc.args) if fc.args else {}
                            result = fn(**args)
                        except TypeError as exc:
                            result = {
                                "status": museum_tools.ActionStatus.FAILED.value,
                                "action": fc.name,
                                "message": f"Invalid arguments for {fc.name}: {exc}",
                            }

                    last_status = result.get("status")
                    executed_tools.append(
                        {"tool": fc.name, "args": dict(fc.args or {}), "result": result}
                    )
                    tool_response_parts.append(
                        types.Part.from_function_response(name=fc.name, response=result)
                    )

                contents.append(types.Content(role="user", parts=tool_response_parts))
                response = self.client.models.generate_content(
                    model=self.model_id,
                    contents=contents,
                    config=config,
                )

            reply_text = response.text or "I could not generate a response. Please try again."
            active_artifact = self.memory.get_active_artifact_id(session_id)

            self.memory.save_turn(
                session_id=session_id,
                role="assistant",
                message=reply_text,
                active_artifact_id=active_artifact,
                action_status=last_status,
            )

            return {
                "session_id": session_id,
                "reply": reply_text,
                "active_artifact_id": active_artifact,
                "action_status": last_status,
                "tool_calls": executed_tools,
                "model_id": self.model_id,
            }

        except Exception as exc:
            error_msg = f"Assistant encountered a backend error and could not complete the request: {exc}"
            self.memory.save_turn(
                session_id=session_id,
                role="assistant",
                message=error_msg,
                action_status=museum_tools.ActionStatus.FAILED.value,
            )
            return {
                "session_id": session_id,
                "reply": error_msg,
                "active_artifact_id": self.memory.get_active_artifact_id(session_id),
                "action_status": museum_tools.ActionStatus.FAILED.value,
                "tool_calls": executed_tools,
                "model_id": self.model_id,
            }
