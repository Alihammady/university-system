"""Locale negotiation and the server-side error message catalog (ADR-011, ADR-020).

Error titles are looked up by their stable ``code``; a test checks both catalogs have the same
keys. Screen text lives in the web app's catalogs (frontend/messages).
"""

from __future__ import annotations

from app.core.config import SUPPORTED_LOCALES

DEFAULT_LOCALE = "en"

MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "bad_request": "The request is not valid.",
        "validation_failed": "Some fields are not valid.",
        "unauthenticated": "You need to sign in.",
        "invalid_credentials": "The email or password is incorrect.",
        "account_locked": "Too many failed attempts. Try again in 15 minutes.",
        "forbidden": "You do not have permission to do this.",
        "not_found": "The resource was not found.",
        "method_not_allowed": "This method is not allowed here.",
        "conflict": "The request conflicts with the current state.",
        "idempotency_key_required": "This request needs an Idempotency-Key header.",
        "idempotency_key_reused": "This Idempotency-Key was already used with a different request.",
        "idempotency_in_progress": "A request with this Idempotency-Key is still running.",
        "invalid_cursor": "The pagination cursor is not valid.",
        "registration_closed": "Registration is not open for this semester.",
        "registration_hold": "You have an active registration hold.",
        "already_enrolled": "You are already enrolled in this course.",
        "prerequisite_missing": "You have not passed the prerequisites for this course.",
        "credit_limit": "This would exceed the maximum credits for the term.",
        "schedule_conflict": "This section overlaps another section in your schedule.",
        "section_full": "The section is full.",
        "already_waitlisted": "You are already on the waitlist for this section.",
        "not_droppable": "This enrollment cannot be dropped.",
        "assessment_closed": "This assessment is not open for submissions.",
        "already_submitted": "You have already submitted this assessment.",
        "grade_locked": "Grades for this section are already submitted or published.",
        "invalid_state": "This action is not allowed in the current state.",
        "self_approval": "You cannot approve your own request.",
        "email_taken": "An account with this email already exists.",
        "university_id_taken": "An account with this university ID already exists.",
        "email_domain": "Use a university email address.",
        "weak_password": "The password does not meet the password rules.",
        "invalid_current_password": "The current password is incorrect.",
        "reset_token_invalid": "This reset link is invalid, already used or expired.",
        "file_rejected": "This file cannot be uploaded.",
        "file_infected": "This file was blocked because it may be harmful.",
        "scan_unavailable": "Files cannot be checked right now. Try again later.",
        "internal_error": "Something went wrong on our side.",
    },
    "ar": {
        "bad_request": "الطلب غير صالح.",
        "validation_failed": "بعض الحقول غير صالحة.",
        "unauthenticated": "يجب عليك تسجيل الدخول.",
        "invalid_credentials": "البريد الإلكتروني أو كلمة المرور غير صحيحة.",
        "account_locked": "محاولات فاشلة كثيرة. حاول مرة أخرى بعد 15 دقيقة.",
        "forbidden": "ليست لديك صلاحية للقيام بذلك.",
        "not_found": "لم يتم العثور على المورد.",
        "method_not_allowed": "هذه الطريقة غير مسموح بها هنا.",
        "conflict": "الطلب يتعارض مع الحالة الحالية.",
        "idempotency_key_required": "يتطلب هذا الطلب ترويسة Idempotency-Key.",
        "idempotency_key_reused": "تم استخدام مفتاح Idempotency-Key هذا مع طلب مختلف.",
        "idempotency_in_progress": "لا يزال طلب بمفتاح Idempotency-Key هذا قيد التنفيذ.",
        "invalid_cursor": "مؤشر الصفحات غير صالح.",
        "registration_closed": "التسجيل غير مفتوح لهذا الفصل.",
        "registration_hold": "لديك حجز نشط على التسجيل.",
        "already_enrolled": "أنت مسجل بالفعل في هذا المقرر.",
        "prerequisite_missing": "لم تنجح في المتطلبات السابقة لهذا المقرر.",
        "credit_limit": "سيتجاوز هذا الحد الأقصى للساعات في الفصل.",
        "schedule_conflict": "تتعارض هذه الشعبة مع شعبة أخرى في جدولك.",
        "section_full": "الشعبة ممتلئة.",
        "already_waitlisted": "أنت بالفعل على قائمة الانتظار لهذه الشعبة.",
        "not_droppable": "لا يمكن حذف هذا التسجيل.",
        "assessment_closed": "هذا التقييم غير مفتوح للتسليم.",
        "already_submitted": "لقد سلّمت هذا التقييم بالفعل.",
        "grade_locked": "تم بالفعل تقديم أو نشر علامات هذه الشعبة.",
        "invalid_state": "هذا الإجراء غير مسموح به في الحالة الحالية.",
        "self_approval": "لا يمكنك الموافقة على طلبك بنفسك.",
        "email_taken": "يوجد حساب بهذا البريد الإلكتروني بالفعل.",
        "university_id_taken": "يوجد حساب بهذا الرقم الجامعي بالفعل.",
        "email_domain": "استخدم بريدًا إلكترونيًا جامعيًا.",
        "weak_password": "كلمة المرور لا تستوفي القواعد المطلوبة.",
        "invalid_current_password": "كلمة المرور الحالية غير صحيحة.",
        "reset_token_invalid": "رابط إعادة التعيين غير صالح أو مستخدم أو منتهي الصلاحية.",
        "file_rejected": "لا يمكن رفع هذا الملف.",
        "file_infected": "تم حظر هذا الملف لأنه قد يكون ضارًا.",
        "scan_unavailable": "لا يمكن فحص الملفات الآن. حاول لاحقًا.",
        "internal_error": "حدث خطأ من جهتنا.",
    },
}


def negotiate_locale(accept_language: str | None) -> str:
    """Pick ``en`` or ``ar`` from an ``Accept-Language`` header, honouring q-values."""
    if not accept_language:
        return DEFAULT_LOCALE
    candidates: list[tuple[float, int, str]] = []
    for position, part in enumerate(accept_language.split(",")):
        pieces = part.strip().split(";")
        language = pieces[0].strip().lower().split("-")[0]
        quality = 1.0
        for parameter in pieces[1:]:
            name, _, value = parameter.strip().partition("=")
            if name == "q":
                try:
                    quality = float(value)
                except ValueError:
                    quality = 0.0
        if language in SUPPORTED_LOCALES and quality > 0:
            candidates.append((-quality, position, language))
    return min(candidates)[2] if candidates else DEFAULT_LOCALE


def translate(code: str, locale: str) -> str:
    catalog = MESSAGES.get(locale, MESSAGES[DEFAULT_LOCALE])
    return catalog.get(code) or MESSAGES[DEFAULT_LOCALE].get(code) or code
