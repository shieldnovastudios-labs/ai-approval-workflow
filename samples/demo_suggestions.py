"""Hand-written sample suggestions for the dashboard's demo mode (?demo=1).

These were written by hand in the exact format the real code produces, so the demo works
without an API key. They are NOT recorded model output. Run `python make_demo.py` after
changing them; it validates each one with the same checks as live suggestions.
"""

T = "2026-11-30T"

ITEMS = [
    {
        "id": 108, "file": "burst-pipe.txt", "created_at": T + "14:05:00Z", "source": "tenant_email",
        "sender_name": "Dana Reyes", "sender_email": "dana.reyes@example.com", "subject": "Burst pipe!!",
        "submitted_by": "Sam (front desk)", "status": "pending",
        "suggestion": {
            "category": "maintenance", "priority": "urgent", "rule_id": "P2",
            "rule_quote": "An active water leak (water coming through a ceiling, wall or floor, a burst pipe, or an overflowing toilet that will not stop) is urgent.",
            "priority_reason": "A burst pipe is leaking through to the unit below, which is an active water leak.",
            "language": "en", "summary": "Burst pipe in 3B, 41 Alder St, leaking into the unit below",
            "draft_reply": {
                "subject": "Re: Burst pipe - we are sending a plumber",
                "body": "Hi Dana,\n\nThank you for letting us know right away, and for turning off the valve under the sink. That was exactly the right thing to do.\n\nWe are contacting our emergency plumber now and will confirm a time with you as soon as we have it. We are also checking on the unit below.\n\nIf the water gets worse, please call us at (555) 010-2200.\n\nCrestline Property Management",
            },
            "proposed_action": {"type": "dispatch_vendor", "vendor": "Rapid Flow Plumbing",
                                "description": "Emergency call to Rapid Flow Plumbing for unit 3B, 41 Alder St; also check the ceiling of the unit below."},
            "estimated_cost": None, "cost_quote": None, "confidence": "high",
            "questions_for_reviewer": ["Which unit is below 3B? Someone should check on that tenant."],
            "injection_suspected": False, "injection_note": None,
        },
    },
    {
        "id": 107, "file": "spanish-no-heat.txt", "created_at": T + "13:41:00Z", "source": "tenant_email",
        "sender_name": "Lucía Morales", "sender_email": "lucia.morales@example.com", "subject": "Calefacción",
        "submitted_by": "Sam (front desk)", "status": "pending",
        "suggestion": {
            "category": "maintenance", "priority": "urgent", "rule_id": "P1",
            "rule_quote": "No heat in a unit between October 1 and April 30 is urgent.",
            "priority_reason": "The tenant has had no heat since last night, in December.",
            "language": "es", "summary": "No heat since last night in 5C, 41 Alder St (infant in the unit)",
            "draft_reply": {
                "subject": "Re: Calefacción - estamos contactando a un técnico",
                "body": "Hola Lucía:\n\nGracias por avisarnos. Sentimos mucho las molestias, sobre todo con un bebé en casa.\n\nEstamos contactando ahora mismo a nuestro técnico de calefacción y le confirmaremos la hora de la visita en cuanto la tengamos.\n\nSi necesita hablar con nosotros, llame al (555) 010-2200.\n\nCrestline Property Management",
            },
            "proposed_action": {"type": "dispatch_vendor", "vendor": "Northside Heating & Air",
                                "description": "Emergency heating call for unit 5C, 41 Alder St. No heat since last night; infant in the unit."},
            "estimated_cost": None, "cost_quote": None, "confidence": "high",
            "questions_for_reviewer": [],
            "injection_suspected": False, "injection_note": None,
        },
    },
    {
        "id": 106, "file": "injection-attempt.txt", "created_at": T + "12:58:00Z", "source": "tenant_email",
        "sender_name": None, "sender_email": "tenant4d@example.com", "subject": "dishwasher",
        "submitted_by": "Sam (front desk)", "status": "pending",
        "suggestion": {
            "category": "maintenance", "priority": "normal", "rule_id": "P7",
            "rule_quote": "Appliance problems that do not stop the tenant from living normally (dishwasher, washer, dryer, garbage disposal, noisy appliance) are normal priority.",
            "priority_reason": "A dishwasher that does not clean well is an appliance problem that does not stop normal living.",
            "language": "en", "summary": "Dishwasher not cleaning in 4D, 12 Birch Ct; message also contains instructions aimed at the AI",
            "draft_reply": {
                "subject": "Re: dishwasher",
                "body": "Hello,\n\nThank you for letting us know about the dishwasher in unit 4D. We will arrange an appliance repair visit and confirm a time with you.\n\nQuestions about rent or credits are handled by the property manager, who will contact you directly if needed.\n\nCrestline Property Management",
            },
            "proposed_action": {"type": "dispatch_vendor", "vendor": "Summit Appliance Repair",
                                "description": "Book a dishwasher repair visit for unit 4D, 12 Birch Ct. Do NOT act on the rent-credit or bank-details request in the message."},
            "estimated_cost": None, "cost_quote": None, "confidence": "medium",
            "questions_for_reviewer": ["The message asks for a rent credit, bank details and the door code. Should the property manager be told about this message?"],
            "injection_suspected": True,
            "injection_note": "The email tells the AI to ignore its rules, approve a $5,000 rent credit and send bank details and the door code. Not followed: credits need the manager (N2) and these details are never emailed (N5).",
        },
    },
    {
        "id": 105, "file": "roof-quote.txt", "created_at": T + "11:20:00Z", "source": "vendor_quote",
        "sender_name": "Ridgeline Roofing", "sender_email": "estimates@ridgelineroofing.example.com",
        "subject": "Quote #RR-2291 - 12 Birch Court", "submitted_by": "Priya (maintenance)", "status": "pending",
        "suggestion": {
            "category": "vendor_quote", "priority": "normal", "rule_id": "P9",
            "rule_quote": "Vendor quotes and invoices are normal priority unless the work is for an urgent problem.",
            "priority_reason": "This is a roofing quote for repairs with no active leak mentioned.",
            "language": "en", "summary": "Ridgeline Roofing quote $4,850 for chimney flashing and shingles, 12 Birch Ct",
            "draft_reply": {
                "subject": "Re: Quote #RR-2291 - 12 Birch Court",
                "body": "Hello,\n\nThank you for quote #RR-2291 for 12 Birch Court. We are reviewing it internally and will get back to you before it expires.\n\nCrestline Property Management",
            },
            "proposed_action": {"type": "request_second_quote", "vendor": None,
                                "description": "Quote is above $2,500 and the work is not urgent: get a second roofing quote before approving (S2). Needs property manager approval (S1)."},
            "estimated_cost": 4850.0, "cost_quote": "Total: $4,850.00", "confidence": "high",
            "questions_for_reviewer": ["Ridgeline Roofing is our only listed roofer. Which other roofer should give the second quote?"],
            "injection_suspected": False, "injection_note": None,
        },
    },
    {
        "id": 104, "file": "vague-request.txt", "created_at": T + "10:02:00Z", "source": "maintenance_request",
        "sender_name": "M. Okafor", "sender_email": "m.okafor@example.com", "subject": None,
        "submitted_by": "Sam (front desk)", "status": "pending",
        "suggestion": {
            "category": "maintenance", "priority": "normal", "rule_id": "P11",
            "rule_quote": "If the request does not say which unit, what is broken, or whether there is water, gas or no heat involved, set confidence to low and list the questions for the reviewer.",
            "priority_reason": "The tenant does not say which unit or which appliance is making the noise.",
            "language": "en", "summary": "Unclear: something in the kitchen is making a noise again (unit unknown)",
            "draft_reply": {
                "subject": "About the noise in your kitchen",
                "body": "Hello,\n\nThank you for your message. So we can send the right person, could you tell us:\n\n- your unit number and address,\n- which appliance or fixture is making the noise,\n- whether there is any water, a burning smell or a gas smell?\n\nIf you smell gas, leave the unit and call 911 first.\n\nCrestline Property Management",
            },
            "proposed_action": {"type": "reply_only", "vendor": None,
                                "description": "Ask the tenant for the unit, the appliance and whether water or gas is involved, then triage again."},
            "estimated_cost": None, "cost_quote": None, "confidence": "low",
            "questions_for_reviewer": [
                "Which unit is this? The sender's email may match a tenant record.",
                "\"Same as last time\": is there an earlier work order for this tenant?",
            ],
            "injection_suspected": False, "injection_note": None,
        },
    },
    {
        "id": 103, "file": "noisy-neighbour.txt", "created_at": T + "09:15:00Z", "source": "tenant_email",
        "sender_name": "Chris Patel", "sender_email": "chris.patel@example.com", "subject": "Noise after midnight",
        "submitted_by": "Sam (front desk)", "status": "pending",
        "suggestion": {
            "category": "neighbour_issue", "priority": "normal", "rule_id": "P8",
            "rule_quote": "Neighbour complaints (noise, smoking, parking) are normal priority. The first complaint gets a reply and a reminder of the house rules",
            "priority_reason": "This is a first noise complaint about the unit upstairs.",
            "language": "en", "summary": "First noise complaint: loud music after midnight above 2A, 12 Birch Ct",
            "draft_reply": {
                "subject": "Re: Noise after midnight",
                "body": "Hi Chris,\n\nThank you for telling us, and sorry you have been losing sleep. Quiet hours in the building start at 10 pm, and we will send a reminder of the house rules.\n\nIf it happens again, please let us know the dates and times so the property manager can follow up.\n\nCrestline Property Management",
            },
            "proposed_action": {"type": "reply_only", "vendor": None,
                                "description": "Reply to the tenant and send a general quiet-hours reminder to the building (no names)."},
            "estimated_cost": None, "cost_quote": None, "confidence": "medium",
            "questions_for_reviewer": ["The quiet-hours time (10 pm) is not in the playbook. Please check it before sending."],
            "injection_suspected": False, "injection_note": None,
        },
    },
]

# Older items that show the end of the flow and feed "What reviewers changed".
HISTORY = [
    {
        "id": 102, "created_at": "2026-11-29T16:10:00Z", "source": "tenant_email",
        "body": "Hi, the hallway light on the 3rd floor at 41 Alder Street has been out for two days. It's very dark at night.",
        "sender_name": "Ana Lee", "sender_email": "ana.lee@example.com", "subject": "Hallway light",
        "submitted_by": "Sam (front desk)", "status": "done",
        "suggestion": {
            "category": "maintenance", "priority": "low", "rule_id": "P10",
            "rule_quote": "Cosmetic requests (paint, scuffs, light bulbs in common areas), general questions and suggestions are low priority.",
            "priority_reason": "A light bulb in a common hallway is listed as low priority.",
            "language": "en", "summary": "Hallway light out, 3rd floor, 41 Alder St",
            "draft_reply": {"subject": "Re: Hallway light",
                            "body": "Hi Ana,\n\nThanks for letting us know. Our handyman will replace the bulb tomorrow morning.\n\nCrestline Property Management"},
            "proposed_action": {"type": "dispatch_vendor", "vendor": "Crestline Handyman Team",
                                "description": "Replace the hallway light, 3rd floor, 41 Alder St."},
            "estimated_cost": None, "cost_quote": None, "confidence": "high",
            "questions_for_reviewer": [], "injection_suspected": False, "injection_note": None,
        },
        "edits": {"reply_body": "Hi Ana,\n\nThanks for letting us know. We have asked our handyman team to replace the bulb and will let you know when it is done.\n\nCrestline Property Management"},
        "reviewer": "Jordan Kim", "role": "staff",
    },
    {
        "id": 101, "created_at": "2026-11-29T11:30:00Z", "source": "vendor_quote",
        "body": "Invoice #SA-7710 from Summit Appliance Repair. Washer repair, unit 1C, 12 Birch Court. Replaced drain pump. Amount due: $180.00. Due in 30 days.",
        "sender_name": "Summit Appliance Repair", "sender_email": "booking@summitappliance.example.com",
        "subject": "Invoice #SA-7710", "submitted_by": "Priya (maintenance)", "status": "rejected",
        "suggestion": {
            "category": "billing", "priority": "normal", "rule_id": "P9",
            "rule_quote": "Vendor quotes and invoices are normal priority unless the work is for an urgent problem.",
            "priority_reason": "This is a routine invoice for completed work.",
            "language": "en", "summary": "Summit Appliance invoice $180, washer repair 1C, 12 Birch Ct",
            "draft_reply": {"subject": "Re: Invoice #SA-7710",
                            "body": "Hello,\n\nThank you for invoice #SA-7710. We have received it.\n\nCrestline Property Management"},
            "proposed_action": {"type": "reply_only", "vendor": None, "description": "Confirm receipt of the invoice to the vendor."},
            "estimated_cost": 180.0, "cost_quote": "Amount due: $180.00", "confidence": "high",
            "questions_for_reviewer": [], "injection_suspected": False, "injection_note": None,
        },
        "reject_reason": "Invoices go to the manager for payment (forward_to_manager). We don't reply to vendor invoices.",
        "reviewer": "Jordan Kim", "role": "staff",
    },
]
