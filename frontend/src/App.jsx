import { useState } from "react";
import "./App.css";
import UploadPanel from "./components/UploadPanel";
import ReportViewer from "./components/ReportViewer";

function App() {
  const [file, setFile] = useState(null);
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(false);

  async function handleGenerate() {
    if (!file) {
      alert("Please choose a file first.");
      return;
    }

    setLoading(true);
    setReport(null);

    const formData = new FormData();
    formData.append("file", file);

    const response = await fetch("http://127.0.0.1:8000/api/analyze", {
      method: "POST",
      body: formData,
    });

    const json = await response.json();

    console.log(json);
    setReport(json);
    setLoading(false);
  }

  return (
    <div className="container">
      <h1>OpenRx</h1>

      <p>AI-powered Medication Optimization</p>

      <UploadPanel
        file={file}
        setFile={setFile}
        handleGenerate={handleGenerate}
        loading={loading}
      />

      <ReportViewer report={report} />
    </div>
  );
}

export default App;