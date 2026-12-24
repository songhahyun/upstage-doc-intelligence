import { NavLink, Route, Routes } from "react-router-dom";

import Logo from "./components/Logo";
import ThemeSwitch from "./components/ThemeSwitch";
import BatchReportPage from "./pages/BatchReportPage";
import BatchUploadPage from "./pages/BatchUploadPage";
import ClassificationReviewPage from "./pages/ClassificationReviewPage";
import ExtractionReviewPage from "./pages/ExtractionReviewPage";
import ReviewQueuePage from "./pages/ReviewQueuePage";

export default function App() {
  return (
    <div className="shell">
      <nav aria-label="Main" className="sidebar">
        <Logo />
        <NavLink to="/" end className="nav-link">
          Upload
        </NavLink>
        <NavLink to="/review" className="nav-link">
          Review queue
        </NavLink>
        <ThemeSwitch />
      </nav>
      <main className="content">
        <Routes>
          <Route path="/" element={<BatchUploadPage />} />
          <Route path="/review" element={<ReviewQueuePage />} />
          <Route path="/review/classification/:taskId" element={<ClassificationReviewPage />} />
          <Route path="/review/extraction/:taskId" element={<ExtractionReviewPage />} />
          <Route path="/batches/:batchId/report" element={<BatchReportPage />} />
        </Routes>
      </main>
    </div>
  );
}
