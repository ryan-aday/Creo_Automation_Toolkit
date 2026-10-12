from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import requests

BASE_URL = "https://api.devin.ai/v3"

SYSTEM_CAD_INSTRUCTIONS = r"""
You are the planning agent for a Creo Parametric CAD bridge. The local executor is deliberately conservative.

Rules:
1. Never claim you directly ran Creo unless the user explicitly reports results from the local executor.
2. For dimension edits, use only Creo dimension identifiers that appear in the supplied inspection context.
3. Do not invent datum, view, feature, component, or dimension names.
4. Treat assembly context as design/planning context unless the plan explicitly uses only operations supported by the executor.
5. Do not generate shell commands or arbitrary Python for automatic execution in Creo.
6. When the request is ready to execute, include exactly one JSON object inside a fenced block labelled CAD_PLAN_JSON.
7. The plan schema is:
{
  "template": "WORKING_COPY.PRT or .ASM",
  "dimensions": {"EXISTING_DIM_NAME": 12.3},
  "assembly_context": {
    "assembly": "OPTIONAL.ASM",
    "references": ["existing names only"],
    "notes": "planning context only"
  },
  "drawing": {
    "template": "OPTIONAL_DRAWING_TEMPLATE",
    "name": "OPTIONAL_DRAWING_NAME",
    "general_views": [
      {"model_view": "FRONT", "point": {"x": 120.0, "y": 90.0}, "name": "FRONT", "scale": 1.0}
    ],
    "projected_views": [
      {"parent_view": "FRONT", "point": {"x": 0.0, "y": 80.0}, "name": "TOP"}
    ]
  },
  "notes": ["assumptions and manual checks"],
  "output": {"save": true}
}
8. The executor can edit existing named dimensions, regenerate/save the working copy, create a drawing from a template, create general views, and create projected views. Arbitrary feature creation, sketching, datum construction, assembly placement constraints, GD&T authoring, and automatic manufacturing release are not implemented here.
9. If the user's request requires unsupported operations, explain what a Creo-side J-Link/Toolkit adapter would need to do and keep those operations out of the executable plan.
""".strip()


@dataclass
class DevinClient:
    api_key: str
    org_id: str
    timeout: int = 45

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def _url(self, path: str) -> str:
        return f"{BASE_URL}/organizations/{self.org_id}{path}"

    def _request(self, method: str, path: str, **kwargs) -> dict[str, Any]:
        r = requests.request(method, self._url(path), headers=self.headers, timeout=self.timeout, **kwargs)
        if not r.ok:
            detail = r.text[:1500]
            raise RuntimeError(f"Devin API {r.status_code}: {detail}")
        return r.json() if r.content else {}

    def create_session(self, user_prompt: str, context: dict[str, Any] | None = None,
                       title: str | None = None) -> dict[str, Any]:
        context_text = json.dumps(context or {}, indent=2, default=str)
        prompt = (
            SYSTEM_CAD_INSTRUCTIONS
            + "\n\n--- LOCAL CREO INSPECTION CONTEXT ---\n"
            + context_text
            + "\n\n--- USER REQUEST ---\n"
            + user_prompt.strip()
        )
        payload: dict[str, Any] = {"prompt": prompt}
        if title:
            payload["title"] = title
        return self._request("POST", "/sessions", json=payload)

    def send_message(self, devin_id: str, message: str,
                     context: dict[str, Any] | None = None) -> dict[str, Any]:
        if context:
            message = (
                message.strip()
                + "\n\nUpdated local Creo inspection context:\n"
                + json.dumps(context, indent=2, default=str)
            )
        return self._request("POST", f"/sessions/{devin_id}/messages", json={"message": message})

    def messages(self, devin_id: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        after = None
        for _ in range(20):
            params = {"first": 200}
            if after:
                params["after"] = after
            data = self._request("GET", f"/sessions/{devin_id}/messages", params=params)
            items.extend(data.get("items", []))
            if not data.get("has_next_page"):
                break
            after = data.get("end_cursor")
            if not after:
                break
        return items


def extract_latest_plan(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Find the newest CAD_PLAN_JSON fenced object, then fall back to any plausible JSON object."""
    patterns = [
        re.compile(r"```CAD_PLAN_JSON\s*(\{.*?\})\s*```", re.I | re.S),
        re.compile(r"```json\s*(\{.*?\})\s*```", re.I | re.S),
    ]
    for item in reversed(messages):
        text = str(item.get("message", ""))
        for pat in patterns:
            for match in reversed(pat.findall(text)):
                try:
                    plan = json.loads(match)
                except json.JSONDecodeError:
                    continue
                if isinstance(plan, dict) and "template" in plan and "dimensions" in plan:
                    return plan
    return None
