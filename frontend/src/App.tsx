import { Link, Route, Routes } from "react-router-dom";

import BatchReportPage from "./pages/BatchReportPage";
import BatchUploadPage from "./pages/BatchUploadPage";
import ClassificationReviewPage from "./pages/ClassificationReviewPage";
import ExtractionReviewPage from "./pages/ExtractionReviewPage";
import ReviewQueuePage from "./pages/ReviewQueuePage";

export default function App() {
  return (
    <>
      <nav>
        <Link to="/">Upload</Link>
        <Link to="/review">Review queue</Link>
      </nav>
      <main>
        <Routes>
          <Route path="/" element={<BatchUploadPage />} />
          <Route path="/review" element={<ReviewQueuePage />} />
          <Route path="/review/classification/:taskId" element={<ClassificationReviewPage />} />
          <Route path="/review/extraction/:taskId" element={<ExtractionReviewPage />} />
          <Route path="/batches/:batchId/report" element={<BatchReportPage />} />
        </Routes>
      </main>
    </>
  );
}
