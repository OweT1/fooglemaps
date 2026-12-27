import { NavLink } from "react-router-dom";

const TABS = [
  { to: "/admin/deals", label: "Deals", end: false },
  { to: "/admin/brands", label: "Brands", end: false },
  { to: "/admin/ingestion", label: "Ingestion", end: true },
];

export default function AdminTabs() {
  return (
    <div className="mb-4 flex gap-2 rounded-lg border border-border bg-card p-2">
      {TABS.map((tab) => (
        <NavLink
          key={tab.to}
          to={tab.to}
          end={tab.end}
          className={({ isActive }) =>
            `flex-1 rounded-md px-3 py-1.5 text-center text-xs font-medium ${
              isActive
                ? "bg-primary text-primary-on"
                : "bg-surface text-content-secondary"
            }`
          }
        >
          {tab.label}
        </NavLink>
      ))}
    </div>
  );
}
