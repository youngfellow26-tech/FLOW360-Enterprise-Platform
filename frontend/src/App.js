import React, { useEffect, useState } from "react";

const API_BASE_URL = process.env.REACT_APP_API_BASE_URL || "";

function App() {
  const [tenants, setTenants] = useState([]);
  const [risk, setRisk] = useState(null);
  const [esg, setEsg] = useState(null);
  const [assetId, setAssetId] = useState("");
  const [serviceState, setServiceState] = useState("Checking authorised service access…");
  const [errors, setErrors] = useState({});

  async function requestJson(path, key, setter, options = {}) {
    try {
      const response = await fetch(`${API_BASE_URL}${path}`, {
        credentials: "same-origin",
        headers: { Accept: "application/json", ...(options.headers || {}) },
        ...options,
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        const message = response.status === 503
          ? "This capability is not configured on the authorised Interworld runtime."
          : response.status === 401 || response.status === 403
            ? "Your current identity or product permissions do not allow this view."
            : "The service did not return a usable result.";
        setErrors((current) => ({ ...current, [key]: message }));
        setter(null);
        return;
      }
      setErrors((current) => ({ ...current, [key]: null }));
      setter(body);
    } catch (_error) {
      setErrors((current) => ({
        ...current,
        [key]: "The FLOW360 API is unreachable from this workspace.",
      }));
      setter(null);
    }
  }

  useEffect(() => {
    requestJson("/", "health", (body) => {
      setServiceState(!body
        ? "Runtime health is unavailable"
        : body.status === "configuration_complete"
          ? "Runtime adapters are configured; operational acceptance is still required"
          : "Runtime is gated: one or more authorised dependencies are not configured");
    });
    requestJson("/tenants", "tenants", setTenants);
  }, []);

  function runRisk() {
    if (!assetId.trim()) {
      setErrors((current) => ({ ...current, risk: "Enter an asset ID from the authorised tenant inventory." }));
      setRisk(null);
      return;
    }
    requestJson(`/ai/risk/${encodeURIComponent(assetId.trim())}`, "risk", setRisk);
  }

  function loadEsg() {
    requestJson("/esg", "esg", setEsg);
  }

  return (
    <main style={{ background: "#0a0f1c", color: "white", minHeight: "100vh", padding: 40 }}>
      <h1>FLOW360 Enterprise Command Center</h1>
      <p role="status" aria-live="polite">{serviceState}</p>

      <section aria-labelledby="tenants-heading">
        <h2 id="tenants-heading">Authorised Mining Workspace</h2>
        {errors.tenants && <p role="status">{errors.tenants}</p>}
        {Array.isArray(tenants) && tenants.length > 0 ? (
          <ul>
            {tenants.map((tenant) => (
              <li key={tenant.tenant_id}>{tenant.display_name || tenant.tenant_id}</li>
            ))}
          </ul>
        ) : !errors.tenants ? (
          <p>No tenant records were returned for the current authorised principal.</p>
        ) : null}
      </section>

      <section aria-labelledby="risk-heading">
        <h2 id="risk-heading">AI Risk Forecast</h2>
        <label htmlFor="asset-id">Authorised asset ID</label>
        <input id="asset-id" value={assetId} onChange={(event) => setAssetId(event.target.value)} />
        <button type="button" onClick={runRisk}>Request Risk Forecast</button>
        {errors.risk && <p role="status">{errors.risk}</p>}
        {risk && <pre>{JSON.stringify(risk, null, 2)}</pre>}
      </section>

      <section aria-labelledby="esg-heading">
        <h2 id="esg-heading">ESG Intelligence</h2>
        <button type="button" onClick={loadEsg}>Load Verified ESG Metrics</button>
        {errors.esg && <p role="status">{errors.esg}</p>}
        {esg && <pre>{JSON.stringify(esg, null, 2)}</pre>}
      </section>

      <section aria-labelledby="map-heading">
        <h2 id="map-heading">3D Global Operations Map</h2>
        <p>Live asset visualisation is unavailable until an authorised tenant-scoped telemetry and asset feed is connected.</p>
      </section>
    </main>
  );
}

export default App;
