"""English + Arabic labels (shown side by side)."""
T = {
    "app": ("Global Visa Autopilot", "الطيار الآلي للتأشيرات"),
    "home": ("Dashboard", "لوحة التحكم"),
    "clients": ("Clients", "العملاء"),
    "new_client": ("New client / intake", "عميل جديد"),
    "applications": ("Applications", "الطلبات"),
    "eligibility": ("Check eligibility", "التحقق من الأهلية"),
    "nationality": ("Nationality (passport code, e.g. PAK)", "الجنسية (رمز الجواز مثل PAK)"),
    "residence": ("Country of residence (e.g. SAU)", "بلد الإقامة (مثل SAU)"),
    "audit": ("Audit log", "سجل التدقيق"),
    "settings": ("Settings", "الإعدادات"),
    "service": ("Service page", "صفحة الخدمة"),
    "passport_image": ("Passport photo page (image)", "صورة صفحة الجواز"),
    "read_mrz": ("Read passport (MRZ)", "قراءة الجواز"),
    "facial_photo": ("Personal photo (white background)", "صورة شخصية (خلفية بيضاء)"),
    "consent": ("The client agrees that their passport data and documents are stored encrypted on this computer and used only for their visa application, and deleted after the retention period.",
                "يوافق العميل على حفظ بيانات جوازه ومستنداته مشفرة على هذا الجهاز واستخدامها فقط لطلب التأشيرة، وحذفها بعد مدة الاحتفاظ."),
    "save": ("Save", "حفظ"),
    "status": ("Status", "الحالة"),
    "destination": ("Destination", "الوجهة"),
    "gov_fee": ("Government fee (paid to the official portal)", "الرسوم الحكومية (تدفع للبوابة الرسمية)"),
    "service_fee": ("Our service fee", "رسوم الخدمة"),
    "start": ("Start application (opens official portal)", "بدء الطلب (يفتح البوابة الرسمية)"),
    "documents": ("Documents (encrypted)", "المستندات (مشفرة)"),
    "visa_pdf": ("Issued visa (PDF)", "التأشيرة الصادرة"),
    "quote": ("Quote", "عرض السعر"),
    "no_guarantee": ("Approval is decided only by the government. We never guarantee a visa.",
                     "قرار الموافقة للحكومة فقط. لا نضمن إصدار التأشيرة."),
    "delete_all": ("Delete all client data", "حذف جميع بيانات العميل"),
}


def t(key: str) -> str:
    en, ar = T.get(key, (key, ""))
    return f'{en} <span class="ar" lang="ar" dir="rtl">{ar}</span>' if ar else en
