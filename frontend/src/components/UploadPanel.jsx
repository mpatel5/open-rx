function UploadPanel({ file, setFile, handleGenerate, loading }) {
  return (
    <div className="upload-panel">
      <input
        type="file"
        onChange={(e) => setFile(e.target.files[0])}
      />

      <button onClick={handleGenerate} disabled={loading}>
        {loading ? "Generating..." : "Generate Report"}
      </button>

      {file && <p>Selected: {file.name}</p>}
    </div>
  );
}

export default UploadPanel;