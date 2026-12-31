"""One-page PDF: what a person needs before registering.

Written by hand in plain English. If a question in forms.py is added, removed or
made optional, change the list here too.
"""
from .pdf import LOGO, ChurchPDF

TITLE = "What you need to register as a member"
INTRO = "Please have these ready before you come. It will make your registration quick and easy."

SECTIONS = [
    ("You must have these", [
        "Your full name (surname and other names)",
        "Your date of birth",
        "Your hometown",
        "Your Ghana Post address (for example, GA-123-4567)",
        "Your church branch",
        "The church groups you belong to (at least one)",
        "Any position you hold in the church. If you have none, say “None”",
        "Whether you have been baptised, and if it was at GCOP",
        "Whether you are single, married, divorced or widowed",
        "A few sentences about yourself, for your brief history",
    ]),
    ("About your family", [
        "If you are married: your husband's or wife's full name and phone number",
        "If your father or mother is alive: their full name",
        "If you have children: the full name of each child",
        "Any other close relatives you want to add: their full name and how they are related to you",
        "For each person: whether they are a member of GCOP, and their phone number if they have one",
    ]),
    ("Bring these too, if you have them", [
        "Your phone number",
        "The phone number of someone we can call in an emergency",
        "The name of your next of kin (your closest family member)",
        "The work you do",
        "The area where you live",
        "The date you joined GCOP. The year is enough if you are not sure",
        "Your welfare card number",
        "Your tithe and dues card number",
    ]),
    ("For your ID card", [
        "A clear photo of yourself. It must be wide or square, not tall",
    ]),
]


def checklist_pdf():
    pdf = ChurchPDF()
    pdf.set_auto_page_break(True, 12)
    pdf.set_margins(18, 14, 18)
    pdf.add_page()
    pdf.image(LOGO, 18, 12, 20)
    pdf.set_xy(42, 13)
    pdf.set_font("DejaVu", "", 10)
    pdf.cell(0, 6, "God's Church of Peace International", ln=True)
    pdf.set_x(42)
    pdf.set_font("DejaVu", "B", 16)
    pdf.cell(0, 9, TITLE, ln=True)
    pdf.set_y(36)
    pdf.set_font("DejaVu", "", 10)
    pdf.multi_cell(0, 5.5, INTRO)
    for heading, items in SECTIONS:
        pdf.ln(3.5)
        pdf.set_font("DejaVu", "B", 12)
        pdf.set_text_color(102, 51, 153)
        pdf.cell(0, 7, heading, ln=True)
        pdf.set_text_color(33, 26, 43)
        pdf.set_font("DejaVu", "", 10.5)
        for item in items:
            pdf.ln(0.8)
            pdf.rect(19, pdf.get_y() + 1, 3.6, 3.6)  # a box to tick
            pdf.set_x(25)
            pdf.multi_cell(0, 5.6, item, align="L")
    return pdf.output(dest="S").encode("latin-1")
