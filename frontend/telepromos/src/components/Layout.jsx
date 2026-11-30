import { Outlet } from "react-router-dom";
import BottomNav from "./BottomNav";

export default function Layout() {
  return (
    <div className="app-shell flex flex-col">
      <main className="flex-1 min-h-0 overflow-y-auto pb-tabbar">
        <Outlet />
      </main>
      <BottomNav />
    </div>
  );
}