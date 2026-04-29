from __future__ import annotations

from app.tools.content_tool import ContentTool
from app.tools.email_tool import EmailTool
from app.tools.file_scan_tool import FileScanTool
from app.tools.github_tool import GitHubTool
from app.tools.web_research_tool import WebResearchTool


class ToolRegistry:
    def github_tool(self) -> GitHubTool:
        return GitHubTool()

    def email_tool(self) -> EmailTool:
        return EmailTool()

    def file_scan(self) -> FileScanTool:
        return FileScanTool()

    def web_research(self) -> WebResearchTool:
        return WebResearchTool()

    def content_tool(self) -> ContentTool:
        return ContentTool()
