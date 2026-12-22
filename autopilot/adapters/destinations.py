"""Assisted adapters for portals not yet verified end-to-end. Facts observed from our server on 2026-11-24."""
from .assisted import AssistedAdapter


class KenyaAdapter(AssistedAdapter):
    id, name = "kenya", "Kenya eTA"
    portal = "https://www.etakenya.go.ke"
    start_url = "https://www.etakenya.go.ke/form/apply/start"
    hosts = ["etakenya.go.ke"]
    human_steps = ["Choose 'Tourists & Visitors', read and tick the declaration (client's consent) and Continue",
                   "Pick country of residence and nationality from the portal's lists",
                   "Use Autofill on the personal/passport pages; upload photo and documents",
                   "Stop at payment (US$30 per 2026-11-03 check)"]
    notes = "Multi-page wizard that creates a server-side draft (draft_id). Mapped up to 'Country of Residence' only."


class EthiopiaAdapter(AssistedAdapter):
    id, name = "ethiopia", "Ethiopia e-Visa"
    portal = "https://www.evisa.gov.et"
    start_url = "https://www.evisa.gov.et/visa"
    hosts = ["evisa.gov.et"]
    human_steps = ["Choose the visa type (Tourist 30 days)", "Use Autofill on each form page",
                   "Stop at 'Continue to a Payment'"]


class QatarA2Adapter(AssistedAdapter):
    id, name = "qatar", "Qatar Hayya A2 (GCC residents)"
    portal = "https://hayya.qa"
    start_url = "https://hayya.qa/en"
    hosts = ["hayya.qa"]
    human_steps = ["Log in to the Hayya account (Veo or client; OTP is entered by a human)",
                   "Apply for an E-Visa -> GCC Residents (A2)", "Use Autofill; job title must match the residence permit",
                   "Stop at payment (QAR 100)"]


class ThailandAdapter(AssistedAdapter):
    id, name = "thailand", "Thailand e-Visa"
    portal = "https://www.thaievisa.go.th"
    start_url = "https://www.thaievisa.go.th/sign-in"
    hosts = ["thaievisa.go.th"]
    human_steps = ["Sign in (or Create Account - confirm e-mail yourself)", "Start a Tourist e-Visa application",
                   "Use Autofill on each page; upload documents", "Stop at the fee payment page"]


class SriLankaAdapter(AssistedAdapter):
    id, name = "srilanka", "Sri Lanka ETA"
    portal = "https://eta.gov.lk"
    start_url = "https://eta.gov.lk/slvisa/"
    hosts = ["eta.gov.lk"]
    human_steps = ["Portal showed 'Maintenance' on 2026-11-24 - try again later", "Use Autofill on each page",
                   "Stop at payment"]


class AzerbaijanAdapter(AssistedAdapter):
    id, name = "azerbaijan", "Azerbaijan ASAN e-Visa"
    portal = "https://evisa.gov.az"
    start_url = "https://evisa.gov.az/en/"
    hosts = ["evisa.gov.az"]
    human_steps = ["Pass the site's security check yourself if shown", "Start a new application",
                   "Use Autofill on each page", "Stop at payment"]
    notes = "Our server got a Cloudflare bot-check page; form never inspected."


class DjiboutiAdapter(AssistedAdapter):
    id, name = "djibouti", "Djibouti e-Visa"
    portal = "https://www.evisa.gouv.dj"
    start_url = "https://www.evisa.gouv.dj/applicant-api/#/"
    hosts = ["evisa.gouv.dj"]
    human_steps = ["Sign up / log in (e-mail confirmation by a human)", "Apply visa", "Use Autofill on each page",
                   "Stop at payment"]
