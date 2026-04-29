from __future__ import annotations

import json
from datetime import datetime

from app.models.action import ActionRecord
from app.services.git_action import GitActionService
from app.tools.content_tool import ContentTool


class ActionEngine:
    def __init__(self) -> None:
        self.content_tool = ContentTool()
        self.git = GitActionService()

    def execute(self, action: ActionRecord) -> ActionRecord:
        if action.requires_approval and action.status != "approved":
            raise PermissionError("Action requires approval before execution.")

        payload = json.loads(action.payload_json)

        if action.action_type == "create_email_draft":
            result = {"status": "draft_ready", "provider": "local", "payload": payload}
        elif action.action_type == "create_github_issue":
            result = {"status": "draft_ready", "provider": "github_draft", "payload": payload}
        elif action.action_type == "save_content_draft":
            result = self.content_tool.save_draft(payload)
        elif action.action_type == "save_lead":
            result = {"status": "saved_local", "payload": payload}
        elif action.action_type == "write_file_proposal":
            result = {"status": "proposal_saved", "payload": payload}
        elif action.action_type == "git_commit":
            result = self.git.execute_commit(payload)
        elif action.action_type == "git_push":
            result = self.git.execute_push(payload.get("branch", ""))
        else:
            raise ValueError(f"Unsupported action type: {action.action_type}")

        action.executed_at = datetime.utcnow()
        action.status = "executed"
        action.error_message = json.dumps(result)
        return action
