import { HashRouter, Routes, Route, Navigate } from "react-router-dom";
import { isDevMode } from "./api";
import { isInTelegram } from "./telegram/webApp";
import { DealsProvider } from "./context/DealsContext";
import { BookmarksProvider } from "./context/BookmarksContext";
import Layout from "./components/Layout";
import DealsPage from "./pages/DealsPage";
import MapPage from "./pages/MapPage";
import BookmarksPage from "./pages/BookmarksPage";
import DealDetailPage from "./pages/DealDetailPage";
import MePage from "./pages/MePage";
import AboutPage from "./pages/AboutPage";
import TelegramGate from "./pages/TelegramGate";
import AdminRoute from "./components/AdminRoute";
import AdminDealsPage from "./pages/AdminDealsPage";
import AdminDealEditPage from "./pages/AdminDealEditPage";
import AdminIngestionPage from "./pages/AdminIngestionPage";
import AdminBrandsPage from "./pages/AdminBrandsPage";

export default function App() {
  const inApp = isInTelegram || isDevMode;

  return (
    <HashRouter>
      {inApp ? (
        <DealsProvider>
          <BookmarksProvider>
            <Routes>
              <Route element={<Layout />}>
                <Route path="/" element={<Navigate to="/deals" replace />} />
                <Route path="/deals" element={<DealsPage />} />
                <Route path="/deal/:id" element={<DealDetailPage />} />
                <Route path="/map" element={<MapPage />} />
                <Route path="/bookmarks" element={<BookmarksPage />} />
                <Route path="/me" element={<MePage />} />
                <Route
                  path="/admin/deals"
                  element={
                    <AdminRoute>
                      <AdminDealsPage />
                    </AdminRoute>
                  }
                />
                <Route
                  path="/admin/deals/:id/edit"
                  element={
                    <AdminRoute>
                      <AdminDealEditPage />
                    </AdminRoute>
                  }
                />
                <Route
                  path="/admin/brands"
                  element={
                    <AdminRoute>
                      <AdminBrandsPage />
                    </AdminRoute>
                  }
                />
                <Route
                  path="/admin/ingestion"
                  element={
                    <AdminRoute>
                      <AdminIngestionPage />
                    </AdminRoute>
                  }
                />
                <Route path="/about" element={<AboutPage />} />
                <Route path="*" element={<Navigate to="/deals" replace />} />
              </Route>
            </Routes>
          </BookmarksProvider>
        </DealsProvider>
      ) : (
        <Routes>
          <Route path="*" element={<TelegramGate />} />
        </Routes>
      )}
    </HashRouter>
  );
}