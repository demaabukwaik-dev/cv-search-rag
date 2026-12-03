"""Every message the user reads, in English and Arabic side by side.
The code fills the values in {braces}."""

MESSAGES = {
    # verdict.py: what the answer could not cover
    "named_missing": {
        "en": "The person named in the request is not among the candidates.",
        "ar": "الشخص المذكور في الطلب غير موجود بين المرشحين.",
    },
    "none_current": {
        "en": "None of the current candidates fits.",
        "ar": "لا يوجد مرشح مناسب بين المرشحين الحاليين.",
    },
    "none_new": {
        "en": "None of the new candidates fits.",
        "ar": "لا يوجد مرشح مناسب بين المرشحين الجدد.",
    },
    "none_in_fields": {
        "en": "No candidate fits within the selected fields: {fields}.",
        "ar": "لا يوجد مرشح مناسب ضمن المجالات المختارة: {fields}.",
    },
    "only_closest": {
        "en": "Only the {n} closest CVs were checked; more candidates may fit.",
        "ar": "فُحصت أقرب {n} سير فقط، وقد يوجد مرشحون مناسبون آخرون.",
    },

    # answer.py: add with nobody new to read
    "list_full": {
        "en": "The list already has {n} candidates, the limit. Start a new conversation to look for others.",
        "ar": "القائمة فيها {n} مرشحين، وهو الحد. ابدأ محادثة جديدة للبحث عن غيرهم.",
    },
    "no_more": {
        "en": "There are no other candidates for this request.",
        "ar": "لا يوجد مرشحون آخرون لهذا الطلب.",
    },

    # experience.py: the years line under each candidate
    "years": {
        "en": "Experience: {y} years",
        "ar": "سنوات الخبرة: {y}",
    },
    "below": {
        "en": "; {gap} year(s) below the minimum of {n}",
        "ar": "؛ أقل من الحد الأدنى ({n}) بفارق {gap}",
    },
    "above": {
        "en": "; {gap} year(s) above the maximum of {n}",
        "ar": "؛ أكثر من الحد الأعلى ({n}) بفارق {gap}",
    },
    "now": {
        "en": "Present",
        "ar": "حالياً",
    },
    "intern": {
        "en": "internship, not counted",
        "ar": "تدريب، لا يُحتسب",
    },
    "unreadable": {
        "en": "Could not read the job dates; check them by hand.",
        "ar": "تعذّرت قراءة تواريخ الوظائف؛ يُرجى مراجعتها يدوياً.",
    },
}


def say(key, arabic, **values):
    """The message in the question's language, with its values filled in."""
    language = "ar" if arabic else "en"
    return MESSAGES[key][language].format(**values)
