from __future__ import annotations


class WebResearchTool:
    def run(self, payload: dict[str, object]) -> list[dict[str, object]]:
        objective = str(payload.get("objective", ""))
        return [
            {
                "lead_name": "Avery Cole",
                "company": "Northstar Apps",
                "website": "https://northstar.example.com",
                "why_they_fit": f"Matched objective: {objective[:60]}",
                "contact_info": "avery@northstar.example.com",
                "confidence_score": 0.84,
            },
            {
                "lead_name": "Jordan Kim",
                "company": "Signal Forge",
                "website": "https://signalforge.example.com",
                "why_they_fit": "Uses modern product development workflows and may benefit from Buildly Labs.",
                "contact_info": "jordan@signalforge.example.com",
                "confidence_score": 0.78,
            },
        ]
