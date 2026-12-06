import { NavLink } from "react-router-dom";
import type { VideoProject } from "../api/types";

export function ProjectStageNav({ project }: { project: VideoProject }) {
  const steps = [
    { to: `/projects/${project.id}/script`, label: "1. Script & Storyboard (SPEC_02)" },
    { to: `/projects/${project.id}/production`, label: "2. Visual, Voice & Render (SPEC_03)" },
    { to: `/projects/${project.id}/review`, label: "3. Final Review & Export (Gate G2)" },
    { to: `/projects/${project.id}/publish`, label: "4. YouTube Publish (Gate G3)" },
  ];

  return (
    <nav
      aria-label="Các bước sản xuất dự án"
      className="rounded-xl border border-slate-800 bg-slate-900/70 p-2 flex flex-wrap items-center gap-2 text-xs"
    >
      {steps.map((st) => (
        <NavLink
          key={st.to}
          to={st.to}
          className={({ isActive }) =>
            `px-3 py-1.5 rounded-lg font-medium transition ${
              isActive
                ? "bg-indigo-600 text-white"
                : "text-slate-300 hover:bg-slate-800 hover:text-white"
            }`
          }
        >
          {st.label}
        </NavLink>
      ))}
      <span className="ml-auto px-2.5 py-1 rounded bg-slate-950 border border-slate-800 text-slate-300">
        Trạng thái: <code>{project.status}</code>
      </span>
    </nav>
  );
}
