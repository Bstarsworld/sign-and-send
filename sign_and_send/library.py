"""
Sign and Send template library: plain-language documents videographers use all the time.

Every document is written for Content 101 (original wording, released under the same license as the rest of this folder),
so there is nothing to attribute and nothing borrowed. They are general-purpose starting points, NOT legal advice:
laws differ by state and country, so have a lawyer look over anything with real money or risk attached.

A document is a title, a category, who signs (roles) and a body. The body is a list of blocks:
  ("h", "Heading")      ("p", "Paragraph text with {{text:Label|Role}} fields inline")
  ("li", ["bullet", ...])  ("sig", "Role", "Label")  ("sigrow", [("Role","Label"), ...])
Field markers inside text:
  {{text:Label|Role}}  {{date:Label|Role}}  {{sig:Label|Role}}  {{check:Label|Role}}  {{num:Label|Role}}
"""
from __future__ import annotations

import re

DISCLAIMER = "General template provided by Content 101. It is not legal advice. Laws differ by place; ask a lawyer when real money or risk is involved."

CATEGORIES = [("releases", "Releases"), ("clients", "Client work"), ("crew", "Crew and talent"), ("production", "Production paperwork")]

CLIENT = "Client"
ME = "Videographer"

DOCS = [
 # ---------------------------------------------------------------- releases
 dict(id="model-release", cat="releases", title="Model / Talent Release", roles=[ME, "Subject"],
  blurb="Permission to use a person's image, voice and likeness in your video.",
  body=[("p", "This release is between {{text:Videographer / company name|Videographer}} (the \"Producer\") and {{text:Subject full name|Subject}} (the \"Subject\")."),
   ("h", "1. Permission"),
   ("p", "The Subject allows the Producer, and the people the Producer works with, to record the Subject on photo, video and audio during the project called {{text:Project name|Subject}} on {{date:Shoot date|Subject}}, and to use the Subject's name, image, voice and likeness in the finished work."),
   ("h", "2. Where it can be used"),
   ("p", "The Producer may edit, copy, publish and share the work in any media, in any country, including websites, social media, advertising, portfolios and festivals, without time limit, unless both sides agree otherwise in writing."),
   ("h", "3. Payment"),
   ("p", "Payment to the Subject: {{text:Amount or none|Subject}}. Apart from that, the Subject expects no further payment, royalty or approval right over the finished work."),
   ("h", "4. Ownership"),
   ("p", "The Producer owns the recordings and the finished work. The Subject keeps ownership of their own name and likeness; this release only gives permission to use them as described above."),
   ("h", "5. Promises"),
   ("p", "The Subject confirms they are 18 or older, are free to give this permission, and will not sue the Producer over the uses described here. If the Subject is under 18, use the Minor Release instead."),
   ("sigrow", [("Subject", "Subject signature"), ("Subject", "Subject date")]),
   ("sig", "Videographer", "Producer signature")]),

 dict(id="location-release", cat="releases", title="Location Release", roles=[ME, "Owner"],
  blurb="Permission from a property owner to shoot at their place.",
  body=[("p", "This release is between {{text:Videographer / company name|Videographer}} (the \"Producer\") and {{text:Owner or manager full name|Owner}} (the \"Owner\")."),
   ("h", "1. The place"),
   ("p", "The Owner controls the property at {{text:Property address|Owner}} (the \"Location\") and allows the Producer to enter and record there for the project {{text:Project name|Owner}} on {{date:Shoot date|Owner}}, from {{text:Start time|Owner}} to {{text:End time|Owner}}."),
   ("h", "2. Use of the recordings"),
   ("p", "The Producer may use the footage, including the Location's appearance and name, in the finished work and in promotion of it, in any media and country, without time limit."),
   ("h", "3. Care of the property"),
   ("p", "The Producer will treat the Location with care, keep to the agreed hours, and fix or pay for damage the Producer's team causes."),
   ("h", "4. Fee"),
   ("p", "Location fee: {{text:Amount or none|Owner}}."),
   ("h", "5. Authority"),
   ("p", "The person signing for the Owner confirms they have the right to give this permission."),
   ("sigrow", [("Owner", "Owner signature"), ("Owner", "Owner date")]), ("sig", "Videographer", "Producer signature")]),

 dict(id="minor-release", cat="releases", title="Minor (Under 18) Release", roles=[ME, "Guardian"],
  blurb="A parent or guardian permits their child to appear in your video.",
  body=[("p", "The Producer, {{text:Videographer / company name|Videographer}}, is making a project called {{text:Project name|Guardian}}."),
   ("p", "I, {{text:Parent or guardian full name|Guardian}}, am the parent or legal guardian of {{text:Child full name|Guardian}}, born {{date:Child date of birth|Guardian}} (the \"Minor\")."),
   ("h", "Permission"),
   ("p", "I allow the Minor to be recorded on photo, video and audio for this project, and I allow the Producer to use the Minor's image, voice, name and likeness in the finished work and in promoting it, in any media, anywhere, without time limit."),
   ("h", "Safety and conditions"),
   ("p", "I understand I may stay on set and that the Producer will keep to the working-hours rules for minors that apply in this place. Anything the Minor will be paid: {{text:Payment or none|Guardian}}."),
   ("p", "I confirm I have the legal right to sign for the Minor."),
   ("sigrow", [("Guardian", "Guardian signature"), ("Guardian", "Guardian date")]), ("sig", "Videographer", "Producer signature")]),

 dict(id="drone-flight-release", cat="releases", title="Drone Flight Permission", roles=[ME, "Owner"],
  blurb="Permission from a property owner to fly a drone over or from their land.",
  body=[("p", "{{text:Owner full name|Owner}} (the \"Owner\") allows {{text:Pilot / company name|Videographer}} (the \"Pilot\") to launch, fly and land an unmanned aircraft at or over {{text:Property address|Owner}} on {{date:Flight date|Owner}}."),
   ("h", "Conditions"),
   ("li", ["The Pilot holds any license, registration and insurance the law requires where the flight takes place.", "The Pilot keeps the aircraft in sight, avoids people not involved in the shoot, and stops if conditions become unsafe.", "The Pilot follows airspace rules and gets any permission needed from the aviation authority.", "The Owner may end the flight at any time."]),
   ("p", "The Pilot may use the footage for the project {{text:Project name|Owner}} in any media."),
   ("sigrow", [("Owner", "Owner signature"), ("Owner", "Owner date")]), ("sig", "Videographer", "Pilot signature")]),

 dict(id="music-license", cat="releases", title="Music Use Permission", roles=[ME, "Artist"],
  blurb="A musician or composer permits their music in your video.",
  body=[("p", "{{text:Artist or composer name|Artist}} (the \"Artist\") gives {{text:Videographer / company name|Videographer}} (the \"Producer\") permission to use the music titled {{text:Song title|Artist}} in the project {{text:Project name|Artist}}."),
   ("h", "What is allowed"),
   ("p", "Use in the finished video and in promoting it, in these places: {{text:Where (online, TV, festivals, ads)|Artist}}. Time: {{text:How long (or no limit)|Artist}}. Area: {{text:Country or worldwide|Artist}}."),
   ("h", "Fee"),
   ("p", "Payment to the Artist: {{text:Amount or none|Artist}}."),
   ("h", "Rights"),
   ("p", "The Artist confirms they own, or control, all rights in the music (the composition and the recording) and that this use does not break anyone else's rights. The Artist keeps ownership of the music."),
   ("sigrow", [("Artist", "Artist signature"), ("Artist", "Artist date")]), ("sig", "Videographer", "Producer signature")]),

 # ---------------------------------------------------------------- client work
 dict(id="video-services-agreement", cat="clients", title="Video Production Services Agreement", roles=[ME, CLIENT],
  blurb="A full client contract: scope, price, schedule, revisions, rights.",
  body=[("p", "This agreement is between {{text:Videographer / company name|Videographer}} (the \"Producer\") and {{text:Client name|Client}} (the \"Client\"), dated {{date:Agreement date|Client}}."),
   ("h", "1. The project"),
   ("p", "The Producer will make: {{text:Describe the video(s) and length|Client}}. Planned shoot date(s): {{text:Shoot dates|Client}}. Delivery date: {{date:Delivery date|Client}}."),
   ("h", "2. Price and payment"),
   ("p", "Total fee: {{text:Total fee|Client}}. Deposit due when signing: {{text:Deposit amount|Client}} (non-refundable; it holds the dates). The rest is due {{text:Due when (on delivery, net 14)|Client}}. Late payments may be charged interest at the highest rate allowed by law, and the Producer may pause work until paid."),
   ("h", "3. Revisions"),
   ("p", "The fee includes {{num:Number of revision rounds|Client}} round(s) of changes to the edit. More rounds are charged at the Producer's normal hourly rate."),
   ("h", "4. Client's part"),
   ("p", "The Client will give access, materials, approvals and feedback on time, and gets any releases needed from people and places that appear. Delays by the Client may move the delivery date and may cost extra."),
   ("h", "5. Rights and credit"),
   ("p", "When the full fee is paid, the Client may use the finished video for its own business in any media. The Producer keeps the raw footage, the project files and the right to show the work in the Producer's portfolio and promotion, unless the parties agree otherwise in writing. Music, stock footage and other third-party material stays under its own license."),
   ("h", "6. Cancellation"),
   ("p", "If the Client cancels, the deposit is kept, and the Client pays for work already done. If the Producer cannot perform because of illness or something outside their control, they will offer new dates or a refund of money paid for work not done."),
   ("h", "7. Liability"),
   ("p", "The Producer's total liability under this agreement is limited to the fee paid. Neither side is responsible for indirect losses."),
   ("h", "8. Whole agreement"),
   ("p", "This is the whole agreement. Changes must be in writing and signed (or accepted through Sign and Send) by both sides."),
   ("sigrow", [("Client", "Client signature"), ("Client", "Client date")]), ("sigrow", [("Videographer", "Producer signature"), ("Videographer", "Producer date")])]),

 dict(id="quote-acceptance", cat="clients", title="Quote and Acceptance", roles=[ME, CLIENT],
  blurb="A one-page price quote the client signs to say yes.",
  body=[("p", "Quote from {{text:Videographer / company name|Videographer}} to {{text:Client name|Videographer}}."),
   ("p", "Project: {{text:Project description|Videographer}}"),
   ("p", "Included: {{text:What is included (hours, deliverables, edits)|Videographer}}"),
   ("p", "Not included: {{text:What is not included|Videographer}}"),
   ("p", "Price: {{text:Total price|Videographer}}   Deposit to book: {{text:Deposit|Videographer}}   Valid until: {{date:Quote valid until|Videographer}}"),
   ("p", "By signing, the Client accepts this quote and agrees to the Producer's terms of work, which can be found in the separately signed services agreement or, if none, are: deposit due at signing, balance due on delivery, two rounds of revisions included."),
   ("sigrow", [("Client", "Client signature"), ("Client", "Client date")])]),

 dict(id="change-order", cat="clients", title="Change Order", roles=[ME, CLIENT],
  blurb="Record an extra request, new price and new delivery date.",
  body=[("p", "This change order updates the agreement between {{text:Videographer / company name|Videographer}} and {{text:Client name|Videographer}} for the project {{text:Project name|Videographer}}."),
   ("p", "Change requested: {{text:Describe the change|Videographer}}"),
   ("p", "Extra cost: {{text:Extra cost|Videographer}}.  New delivery date: {{date:New delivery date|Videographer}}."),
   ("p", "All other terms of the original agreement stay the same."),
   ("sigrow", [("Client", "Client signature"), ("Client", "Client date")]), ("sig", "Videographer", "Producer signature")]),

 dict(id="delivery-acceptance", cat="clients", title="Delivery and Final Approval", roles=[ME, CLIENT],
  blurb="The client confirms they received and approved the final video.",
  body=[("p", "{{text:Client name|Client}} confirms that {{text:Videographer / company name|Videographer}} delivered the final version of {{text:Project name|Client}} on {{date:Delivery date|Client}}, in these formats: {{text:Delivered files|Client}}."),
   ("p", "The Client has reviewed the work and accepts it. Any further changes are a new job and are charged separately."),
   ("sigrow", [("Client", "Client signature"), ("Client", "Client date")])]),

 dict(id="nda", cat="clients", title="Mutual Non-Disclosure Agreement", roles=[ME, CLIENT],
  blurb="Both sides keep each other's private information private.",
  body=[("p", "{{text:Your name / company|Videographer}} and {{text:Other party name|Client}} (the \"Parties\") will share private information while discussing {{text:Purpose (a film project, for example)|Client}}. Starting on {{date:Effective date|Client}}:"),
   ("li", ["Each Party will keep the other's private information secret and use it only for that purpose.", "Private information means anything marked or reasonably understood as confidential. It does not include things that are already public, that the receiving Party already knew, or that it learns lawfully from someone else.", "A Party may share it with its own staff and advisers who need it and who are bound to the same rules, or when a court or law requires it (after telling the other Party where allowed).", "These duties last for 3 years from the date above, and for trade secrets as long as they remain secret.", "On request, each Party will return or delete the other's private information."]),
   ("sigrow", [("Client", "Other party signature"), ("Client", "Other party date")]), ("sig", "Videographer", "Your signature")]),

 dict(id="copyright-assignment", cat="clients", title="Copyright Transfer (Work for Hire Assignment)", roles=[ME, CLIENT],
  blurb="Transfer ownership of the finished video to the client.",
  body=[("p", "{{text:Videographer / company name|Videographer}} (the \"Producer\") transfers to {{text:Client name|Videographer}} (the \"Client\") the copyright in the finished video called {{text:Project name|Videographer}}, effective when the Producer has received the full payment of {{text:Total fee|Videographer}}."),
   ("p", "The Producer keeps the right to show the video in the Producer's portfolio and to keep a copy of the footage. Third-party music, stock footage and fonts keep their own licenses and are not transferred."),
   ("sigrow", [("Videographer", "Producer signature"), ("Videographer", "Producer date")]), ("sig", "Client", "Client signature")]),

 # ---------------------------------------------------------------- crew and talent
 dict(id="crew-deal-memo", cat="crew", title="Crew Deal Memo", roles=[ME, "Crew"],
  blurb="Hire a crew member for a shoot: role, rate, hours, credit.",
  body=[("p", "{{text:Videographer / company name|Videographer}} (the \"Producer\") hires {{text:Crew member name|Crew}} (the \"Crew Member\") for the project {{text:Project name|Crew}}."),
   ("p", "Role: {{text:Role (2nd camera, sound, editor)|Crew}}.  Dates: {{text:Dates|Crew}}.  Call time: {{text:Call time|Crew}}."),
   ("p", "Rate: {{text:Rate (day, hourly or flat)|Crew}}.  Overtime: {{text:Overtime terms|Crew}}.  Paid by: {{date:Payment date|Crew}}."),
   ("p", "The Crew Member is an independent contractor, not an employee, and is responsible for their own taxes. Work they make on this project belongs to the Producer, and the Crew Member assigns any rights in it to the Producer. They may show it in their reel after the Producer releases it."),
   ("p", "The Crew Member will keep the Producer's and the Client's private information private. Screen credit: {{text:Credit wording or none|Crew}}."),
   ("sigrow", [("Crew", "Crew member signature"), ("Crew", "Crew member date")]), ("sig", "Videographer", "Producer signature")]),

 dict(id="independent-contractor", cat="crew", title="Independent Contractor Agreement", roles=[ME, "Contractor"],
  blurb="Ongoing freelance work with an editor, shooter or designer.",
  body=[("p", "{{text:Your name / company|Videographer}} (the \"Company\") and {{text:Contractor name|Contractor}} (the \"Contractor\") agree, starting {{date:Start date|Contractor}}:"),
   ("li", ["The Contractor will do: {{text:Services|Contractor}}.", "The Company pays: {{text:Rate and payment schedule|Contractor}}.", "The Contractor decides how and when the work is done, uses their own equipment and is responsible for their own taxes and insurance. They are not an employee.", "Everything made for the Company under this agreement belongs to the Company; the Contractor assigns their rights in it.", "Both sides keep each other's private information private.", "Either side may end this agreement with 14 days' written notice. The Company pays for work done up to that point."]),
   ("sigrow", [("Contractor", "Contractor signature"), ("Contractor", "Contractor date")]), ("sig", "Videographer", "Company signature")]),

 dict(id="actor-agreement", cat="crew", title="Actor / On-Camera Talent Agreement", roles=[ME, "Talent"],
  blurb="Hire on-camera talent: pay, schedule, use of performance.",
  body=[("p", "{{text:Videographer / company name|Videographer}} (the \"Producer\") hires {{text:Talent full name|Talent}} (the \"Talent\") to perform in {{text:Project name|Talent}}, playing {{text:Role|Talent}}."),
   ("p", "Shoot date(s): {{text:Dates|Talent}}.  Pay: {{text:Pay|Talent}}, due {{date:Pay date|Talent}}."),
   ("p", "The Producer owns the recordings and may use the Talent's performance, name, voice and likeness in the finished work and in promoting it, in any media and anywhere, without time limit. The Talent will be on time and follow reasonable directions, and the Producer will keep the set safe and respectful. Screen credit: {{text:Credit or none|Talent}}."),
   ("sigrow", [("Talent", "Talent signature"), ("Talent", "Talent date")]), ("sig", "Videographer", "Producer signature")]),

 dict(id="intern-volunteer", cat="crew", title="Volunteer / Student Crew Waiver", roles=[ME, "Volunteer"],
  blurb="Unpaid help on a student or passion project, with safety acknowledgments.",
  body=[("p", "{{text:Volunteer name|Volunteer}} volunteers to help with {{text:Project name|Volunteer}} run by {{text:Videographer / company name|Videographer}} on {{date:Date|Volunteer}}. The help is unpaid and is not employment."),
   ("p", "The Volunteer understands that film sets can involve equipment, cables, lights and travel, agrees to follow safety instructions, and accepts the ordinary risks of taking part. The Volunteer allows the Producer to use their image in behind-the-scenes material, and anything they make for the project belongs to the Producer."),
   ("sigrow", [("Volunteer", "Volunteer signature"), ("Volunteer", "Volunteer date")])]),

 # ---------------------------------------------------------------- production paperwork
 dict(id="call-sheet-ack", cat="production", title="Call Sheet Acknowledgment", roles=[ME, "Crew"],
  blurb="Cast and crew confirm they got the call time, place and safety notes.",
  body=[("p", "Project: {{text:Project name|Videographer}}.  Date: {{date:Shoot date|Videographer}}.  Location: {{text:Location|Videographer}}.  Call time: {{text:Call time|Videographer}}.  Nearest hospital: {{text:Hospital|Videographer}}.  Emergency contact: {{text:Producer phone|Videographer}}."),
   ("p", "I received the call sheet for this shoot, I know where and when to be, and I have read the safety notes."),
   ("p", "Name: {{text:Your name|Crew}}"),
   ("sigrow", [("Crew", "Signature"), ("Crew", "Date")])]),

 dict(id="equipment-rental", cat="production", title="Equipment Rental Agreement", roles=[ME, "Renter"],
  blurb="Lend or rent out cameras, lenses and lights with a damage clause.",
  body=[("p", "{{text:Owner / company name|Videographer}} (the \"Owner\") rents to {{text:Renter name|Renter}} (the \"Renter\") this equipment: {{text:Equipment list and serial numbers|Renter}}."),
   ("p", "Rental period: {{date:Pickup date|Renter}} to {{date:Return date|Renter}}.  Fee: {{text:Rental fee|Renter}}.  Security deposit: {{text:Deposit|Renter}}, returned when the equipment is back in the same condition apart from normal wear."),
   ("p", "The Renter is responsible for the equipment from pickup to return, will use it with care, will not lend it to anyone else, and will pay for repair or replacement if it is lost, stolen or damaged. Late returns cost {{text:Late fee per day|Renter}} per day."),
   ("sigrow", [("Renter", "Renter signature"), ("Renter", "Renter date")]), ("sig", "Videographer", "Owner signature")]),

 dict(id="shoot-risk-waiver", cat="production", title="On-Set Risk Acknowledgment and Waiver", roles=[ME, "Participant"],
  blurb="Participants acknowledge risks of an on-location or action shoot.",
  body=[("p", "{{text:Participant name|Participant}} is taking part in a shoot for {{text:Project name|Participant}} by {{text:Videographer / company name|Videographer}} on {{date:Date|Participant}}, which includes: {{text:Describe any physical activity, stunts, water, heights or vehicles|Participant}}."),
   ("p", "I understand there are risks, I am taking part by choice and in good health, I will follow safety instructions, and I may stop at any time. To the extent the law allows, I accept these risks and will not hold the Producer responsible for injuries that are not caused by the Producer's own carelessness."),
   ("sigrow", [("Participant", "Participant signature"), ("Participant", "Participant date")])]),

 dict(id="client-feedback-signoff", cat="production", title="Script / Storyboard Approval", roles=[CLIENT],
  blurb="The client signs off on the script or storyboard before the shoot.",
  body=[("p", "{{text:Client name|Client}} has reviewed the {{text:Script or storyboard|Client}} for {{text:Project name|Client}}, version {{text:Version|Client}}, and approves it for production."),
   ("p", "Changes after this approval may cost extra and move the delivery date."),
   ("sigrow", [("Client", "Client signature"), ("Client", "Client date")])]),
]

try:                                    # more documents for creators and brand deals
    from .library_creators import DOCS as _CREATOR_DOCS
except ImportError:                     # run as a plain module
    from library_creators import DOCS as _CREATOR_DOCS
DOCS += _CREATOR_DOCS
CATEGORIES.insert(1, ("creators", "Creators and brand deals"))


# --------------------------------------------------------------------------- #
# Inline fields
# --------------------------------------------------------------------------- #

MARK = re.compile(r"\{\{(text|date|sig|check|num):([^|}]*)\|([^}]*)\}\}")


def inline(text: str) -> list[tuple]:
    """Split a paragraph into words and fields: ("w", word) or ("f", kind, label, role)."""
    out, pos = [], 0
    for m in MARK.finditer(text):
        out += [("w", w) for w in text[pos:m.start()].split()]
        out.append(("f", m.group(1), m.group(2).strip(), m.group(3).strip()))
        pos = m.end()
    out += [("w", w) for w in text[pos:].split()]
    return out


def catalog() -> list[dict]:
    return [{"id": d["id"], "title": d["title"], "category": d["cat"], "blurb": d["blurb"], "roles": d["roles"]} for d in DOCS]


def by_id(doc_id: str) -> dict | None:
    return next((d for d in DOCS if d["id"] == doc_id), None)
