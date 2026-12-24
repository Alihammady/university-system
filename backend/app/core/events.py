"""Domain event types (docs/module-interfaces.md §4). Consumers come in later phases."""

from __future__ import annotations

from typing import Final

ENROLLMENT_CHANGED: Final = "EnrollmentChanged"
WAITLIST_PROMOTED: Final = "WaitlistPromoted"
SEAT_RELEASED: Final = "SeatReleased"
QUIZ_GRADED: Final = "QuizGraded"
GRADE_PUBLISHED: Final = "GradePublished"
GRADE_AMENDED: Final = "GradeAmended"
GRADES_SUBMITTED: Final = "GradesSubmitted"
APPROVAL_REQUESTED: Final = "ApprovalRequested"
APPROVAL_DECIDED: Final = "ApprovalDecided"
APPROVAL_EXPIRED: Final = "ApprovalExpired"
PROPOSAL_EXPIRED: Final = "ProposalExpired"
PROPOSAL_CONFIRMED: Final = "ProposalConfirmed"
REQUEST_SUBMITTED: Final = "RequestSubmitted"
REQUEST_DECIDED: Final = "RequestDecided"
REQUEST_FORWARDED: Final = "RequestForwarded"
RISK_ALERT_RAISED: Final = "RiskAlertRaised"
PREDICTIONS_REFRESHED: Final = "PredictionsRefreshed"
SPEND_LIMIT_REACHED: Final = "SpendLimitReached"
SECURITY_EVENT: Final = "SecurityEvent"
USER_CREATED: Final = "UserCreated"
USER_DEACTIVATED: Final = "UserDeactivated"
ROLE_GRANTED: Final = "RoleGranted"
SEMESTER_ACTIVATED: Final = "SemesterActivated"
COURSE_CHANGED: Final = "CourseChanged"
SECTION_CREATED: Final = "SectionCreated"
INSTRUCTOR_ASSIGNED: Final = "InstructorAssigned"
SUBMISSION_RECEIVED: Final = "SubmissionReceived"
ATTENDANCE_RECORDED: Final = "AttendanceRecorded"
MATERIAL_PUBLISHED: Final = "MaterialPublished"
ANNOUNCEMENT_PUBLISHED: Final = "AnnouncementPublished"

EVENT_TYPES: Final = frozenset(
    value for name, value in dict(globals()).items() if name.isupper() and isinstance(value, str)
)
