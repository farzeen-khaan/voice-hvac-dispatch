"""Build vapi/assistant.json from the prompt and the app's own enums.

Tool schemas are generated, not hand-written, so the categories the agent may send
always match what the server accepts.

    python scripts/build_assistant.py https://your-app.example.com
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.enums import EquipmentType, IssueCategory  # noqa: E402

CONFIRMED = {
    "type": "boolean",
    "description": "True only after the caller said yes to a read-back of these details.",
}


def _tool(name: str, description: str, properties: dict, required: list[str], url: str):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
        "server": {"url": url},
    }


def build(base_url: str) -> dict:
    url = base_url.rstrip("/") + "/voice/tools"
    s = {"type": "string"}
    customer_fields = {
        "first_name": s,
        "last_name": s,
        "phone": s,
        "email": s,
        "street": s,
        "unit": s,
        "city": s,
        "state": {"type": "string", "description": "2-letter US state code"},
        "zip_code": s,
    }
    tools = [
        _tool(
            "lookup_customer",
            "Find an existing customer by phone number, with any open jobs.",
            {"phone": s},
            ["phone"],
            url,
        ),
        _tool(
            "check_service_area",
            "Check whether a ZIP code is in our service area.",
            {"zip_code": s},
            ["zip_code"],
            url,
        ),
        _tool(
            "save_customer",
            "Create a new customer, or update one when customer_id is given. "
            "Only after the caller confirmed a read-back.",
            {
                "customer_id": {"type": "string", "description": "Set to update an existing one"},
                **customer_fields,
                "caller_confirmed": CONFIRMED,
            },
            ["caller_confirmed"],
            url,
        ),
        _tool(
            "create_service_request",
            "Open a service job for a saved customer. Returns urgency, any safety "
            "instructions to read, and arrival windows to offer.",
            {
                "customer_id": s,
                "issue_category": {"type": "string", "enum": [e.value for e in IssueCategory]},
                "equipment_type": {"type": "string", "enum": [e.value for e in EquipmentType]},
                "description": s,
                "indoor_temp_f": {"type": "integer"},
                "vulnerable_occupants": {
                    "type": "boolean",
                    "description": "Baby, elderly person or someone with a medical condition home",
                },
                "caller_confirmed": CONFIRMED,
            },
            ["customer_id", "issue_category", "description", "caller_confirmed"],
            url,
        ),
        _tool(
            "get_available_windows",
            "List open arrival windows for a job.",
            {"job_id": s},
            ["job_id"],
            url,
        ),
        _tool(
            "book_window",
            "Book the arrival window the caller chose.",
            {
                "job_id": s,
                "date": {"type": "string", "description": "YYYY-MM-DD from the window offered"},
                "start_hour": {"type": "integer"},
            },
            ["job_id", "date", "start_hour"],
            url,
        ),
    ]
    prompt = (ROOT / "vapi" / "prompt.md").read_text().format(company_name=config.COMPANY_NAME)
    return {
        "name": f"{config.COMPANY_NAME} receptionist",
        "firstMessage": f"Thanks for calling {config.COMPANY_NAME}. How can I help you today?",
        "model": {
            "provider": "openai",
            "model": "gpt-4o",
            "temperature": 0.3,
            "messages": [{"role": "system", "content": prompt}],
            "tools": tools,
        },
    }


if __name__ == "__main__":
    base = sys.argv[1] if len(sys.argv) > 1 else "https://YOUR-DEPLOYMENT-URL"
    out = ROOT / "vapi" / "assistant.json"
    out.write_text(json.dumps(build(base), indent=2) + "\n")
    print(f"wrote {out.relative_to(ROOT)}")
