export type Role = "student" | "instructor" | "admin" | "dept_head" | "registrar";

export type Me = {
  id: string;
  email: string;
  full_name_en: string;
  full_name_ar: string | null;
  preferred_locale: "en" | "ar";
  roles: Role[];
  primary_role: Role | null;
  grants: { role: Role; scope_type: string; scope_id: string | null }[];
  permissions: string[];
  university_id?: string | null;
};

export type Meeting = { weekday: number; start_time: string; end_time: string; room: string | null };

export type Section = {
  id: string;
  section_code: string;
  capacity: number;
  enrolled_count: number;
  waitlist_capacity: number;
  waitlist_count: number;
  status: string;
  semester_id: string;
  semester_code: string;
  course_id: string;
  course_code: string;
  title_en: string;
  title_ar: string | null;
  credits: number;
  department_code: string;
  instructor_names: string | null;
  meetings: Meeting[] | null;
  enrollment_id?: string;
  position?: number;
};

export type Page<T> = { items: T[]; next_cursor: string | null };
export type Items<T> = { items: T[] };
