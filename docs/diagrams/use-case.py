"""UML use case diagram: University Management System (after ADR-019, no Advisor role).

Editable source. Run:  python docs/diagrams/use-case.py
Writes docs/diagrams/use-case.svg next to this file. The SVG can also be
edited directly in any vector editor (Inkscape, draw.io, Figma).
"""
from pathlib import Path

W, H = 1400, 1060
INK, BLUE, ORANGE = "#1d2b44", "#4a6fa5", "#c77700"
out: list[str] = []
a = out.append

a(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
  f'font-family="Segoe UI, Arial, sans-serif">')
a('<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" '
  'orient="auto-start-reverse"><path d="M0 0L10 5L0 10" fill="none" stroke="#444" stroke-width="1.5"/></marker></defs>')
a(f'<rect width="{W}" height="{H}" fill="#ffffff"/>')

# ---- system boundary -------------------------------------------------------
a(f'<rect x="220" y="50" width="960" height="880" rx="6" fill="#f7f9fc" stroke="#33415c" stroke-width="2"/>')
a(f'<text x="700" y="82" text-anchor="middle" font-size="20" font-weight="600" fill="{INK}">'
  'University Management System</text>')


def usecase(cx, cy, label, rx=150, ry=22, fill="#ffffff", stroke=BLUE):
    a(f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
    a(f'<text x="{cx}" y="{cy + 5}" text-anchor="middle" font-size="14" fill="{INK}">{label}</text>')


def note(x, y, text, anchor="middle"):
    a(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="11.5" font-style="italic" fill="#667">{text}</text>')


def actor(x, y, name):
    a(f'<g stroke="{INK}" stroke-width="2" fill="none"><circle cx="{x}" cy="{y - 38}" r="11"/>'
      f'<line x1="{x}" y1="{y - 27}" x2="{x}" y2="{y + 5}"/>'
      f'<line x1="{x - 18}" y1="{y - 14}" x2="{x + 18}" y2="{y - 14}"/>'
      f'<line x1="{x}" y1="{y + 5}" x2="{x - 14}" y2="{y + 28}"/>'
      f'<line x1="{x}" y1="{y + 5}" x2="{x + 14}" y2="{y + 28}"/></g>')
    a(f'<text x="{x}" y="{y + 48}" text-anchor="middle" font-size="15" font-weight="600" fill="{INK}">{name}</text>')


def system_actor(cx, cy, name, w=190):
    a(f'<rect x="{cx - w / 2}" y="{cy - 26}" width="{w}" height="52" rx="4" fill="#eef1f6" '
      f'stroke="{INK}" stroke-width="1.6"/>')
    a(f'<text x="{cx}" y="{cy - 6}" text-anchor="middle" font-size="12" fill="#556">«system»</text>')
    a(f'<text x="{cx}" y="{cy + 14}" text-anchor="middle" font-size="15" font-weight="600" fill="{INK}">{name}</text>')


def assoc(x1, y1, x2, y2):
    a(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{INK}" stroke-width="1.3"/>')


def depends(x1, y1, x2, y2, label, lx, ly, anchor="middle"):
    a(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#444" stroke-width="1.4" '
      f'stroke-dasharray="6 4" marker-end="url(#arr)"/>')
    a(f'<text x="{lx}" y="{ly}" text-anchor="{anchor}" font-size="12" fill="#444">{label}</text>')


# ---- layout ----------------------------------------------------------------
L, M, R = 420, 700, 980          # column centres inside the boundary
LE, RE = L - 150, R + 150        # outer ellipse edges for associations

student = [(140, "View courses &amp; schedule"), (195, "View grades &amp; GPA"),
           (250, "View attendance"), (305, "Submit assignment"), (360, "Take timed quiz"),
           (415, "Register / drop section"), (470, "Submit academic request"),
           (525, "View recommendations")]
registrar = [(680, "Handle academic request"), (735, "Review student performance"),
             (790, "Receive risk alerts")]
instructor = [(140, "View roster"), (195, "Record attendance"), (250, "Create assignment / quiz"),
              (305, "Upload materials / announce"), (360, "Enter &amp; publish grades"),
              (415, "Request grade amendment")]
admin = [(600, "Manage accounts &amp; roles"), (655, "Manage courses, semesters, sections"),
         (710, "Manage registration &amp; overrides"), (765, "View analytics &amp; audit log"),
         (820, "Configure AI &amp; spend limits")]

STUDENT_XY, REGISTRAR_XY = (110, 340), (110, 745)
INSTRUCTOR_XY, DEPTHEAD_XY, ADMIN_XY = (1290, 290), (1290, 515), (1290, 720)
APPROVE = (M, 510)

# ---- associations (drawn first, under the ellipses) ----------------------
for y, _ in student:
    assoc(STUDENT_XY[0] + 30, STUDENT_XY[1] - 10, LE, y)
for y, _ in registrar:
    assoc(REGISTRAR_XY[0] + 30, REGISTRAR_XY[1] - 10, LE, y)
# registrar approves: elbow through the empty band between the student and registrar groups
a(f'<polyline points="{REGISTRAR_XY[0] + 20},{REGISTRAR_XY[1] - 40} 200,600 {APPROVE[0]},600 '
  f'{APPROVE[0]},{APPROVE[1] + 26}" fill="none" stroke="{INK}" stroke-width="1.3"/>')
for y, _ in instructor:
    assoc(INSTRUCTOR_XY[0] - 30, INSTRUCTOR_XY[1] - 10, RE, y)
for y, _ in admin:
    assoc(ADMIN_XY[0] - 30, ADMIN_XY[1] - 10, RE, y)
assoc(DEPTHEAD_XY[0] - 40, DEPTHEAD_XY[1] - 10, APPROVE[0] + 110, APPROVE[1])          # dept head approves
assoc(150, 865, LE, 865)                                                                # ML service
assoc(M, 980, M, 822)                                                                   # AI Manager Agent

# ---- use cases -------------------------------------------------------------
for y, t in student:
    usecase(L, y, t)
for y, t in registrar:
    usecase(L, y, t)
for y, t in instructor:
    usecase(R, y, t)
for y, t in admin:
    usecase(R, y, t)

usecase(M, 140, "Log in / switch language", rx=110, fill="#eef4ff")
note(M, 177, "«include»d by every use case")
usecase(M, 415, "Check eligibility", rx=100, fill="#eef4ff")
usecase(*APPROVE, "Approve sensitive operation", rx=110, ry=26, fill="#fff4e5", stroke=ORANGE)
usecase(M, 700, "Confirm AI proposal", rx=100, fill="#eef4ff")
usecase(M, 800, "Ask AI assistant", rx=100, fill="#eef4ff")
note(M + 10, 846, "available in every portal;", anchor="start")
note(M + 10, 861, "includes course-planning help", anchor="start")
usecase(L, 865, "Score students nightly", fill="#eef4ff")

# ---- include / extend / trigger relationships ------------------------------
depends(570, 415, 598, 415, "«include»", 585, 397)
depends(850, 433, 785, 492, "«include»", 840, 470, "start")
depends(842, 588, 795, 528, "«include»", 822, 570, "end")
depends(858, 693, 750, 534, "«include»", 795, 628, "end")
depends(M, 776, M, 724, "«extend»", M + 10, 755, "start")
depends(L, 843, L, 814, "creates", L + 10, 834, "start")

# ---- actors ------------------------------------------------------------------
actor(*STUDENT_XY, "Student")
actor(*REGISTRAR_XY, "Registrar")
actor(*INSTRUCTOR_XY, "Instructor")
actor(*DEPTHEAD_XY, "Dept Head")
actor(*ADMIN_XY, "Admin")
system_actor(110, 865, "ML Service", w=150)
system_actor(M, 1005, "AI Manager Agent")

a('</svg>')
Path(__file__).with_suffix(".svg").write_text("\n".join(out), encoding="utf-8")
