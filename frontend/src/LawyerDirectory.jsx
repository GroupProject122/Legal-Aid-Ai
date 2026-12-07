import { useCallback, useEffect, useState } from "react";
import "./LawyerDirectory.css";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "";
const PAGE_SIZE = 100;

function displayStatus(status = "") {
  return status.replaceAll("_", " ");
}

function locationText(lawyer) {
  return [lawyer.city, lawyer.district, lawyer.state]
    .filter(Boolean)
    .join(", ") || "Delhi";
}

export default function LawyerDirectory() {
  const [result, setResult] = useState({ items: [], total: 0, has_more: false });
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(null);
  const [profileLoading, setProfileLoading] = useState(false);

  const loadLawyers = useCallback(async ({ reset = true } = {}) => {
    const nextOffset = reset ? 0 : offset;
    reset ? setLoading(true) : setLoadingMore(true);
    setError("");
    try {
      const params = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String(nextOffset),
      });
      const response = await fetch(`${API_BASE}/api/lawyers?${params.toString()}`);
      if (!response.ok) throw new Error("Unable to load Delhi lawyer profiles. Please try again.");
      const data = await response.json();
      setResult((previous) => ({
        ...data,
        items: reset ? (data.items || []) : [...previous.items, ...(data.items || [])],
      }));
      setOffset(nextOffset + (data.items || []).length);
    } catch (err) {
      setError(err.message || "Something went wrong while loading the directory.");
    } finally {
      setLoading(false);
      setLoadingMore(false);
    }
  }, [offset]);

  useEffect(() => {
    loadLawyers({ reset: true });
  }, []); // Load the Delhi directory automatically.

  async function openProfile(id) {
    setSelected(null);
    setProfileLoading(true);
    setError("");
    try {
      const response = await fetch(`${API_BASE}/api/lawyers/${id}`);
      if (!response.ok) throw new Error("Unable to load this profile.");
      setSelected(await response.json());
    } catch (err) {
      setError(err.message || "Unable to load this profile.");
    } finally {
      setProfileLoading(false);
    }
  }

  return (
    <main className="lawyer-directory">
      <header className="lawyer-directory__header">
        <p className="lawyer-directory__eyebrow">LEGAL AID AI</p>
        <h1>Delhi Lawyer Directory</h1>
        <p>Browse lawyer profiles practising in Delhi and view their available details.</p>
      </header>

      {error && <p className="lawyer-directory__error" role="alert">{error}</p>}

      <div className="lawyer-directory__list-heading">
        <h2>Available lawyer profiles</h2>
        <p className="lawyer-directory__count">
          {result.total || 0} {result.total === 1 ? "profile" : "profiles"} available
        </p>
      </div>

      {loading ? (
        <p className="lawyer-directory__message">Loading Delhi lawyer profiles…</p>
      ) : (
        <>
          <section className="lawyer-directory__grid" aria-label="Delhi lawyer profiles">
            {result.items.map((lawyer) => (
              <article className="lawyer-card" key={lawyer.id}>
                <h3>{lawyer.full_name}</h3>
                <p className="lawyer-card__location">
                  <strong>Location:</strong> {locationText(lawyer)}
                </p>
                <p>
                  <strong>Practice areas:</strong>{" "}
                  {lawyer.specializations?.length
                    ? lawyer.specializations.join(" · ")
                    : "Not listed"}
                </p>
                <p className="lawyer-card__status">
                  Credential status: {displayStatus(lawyer.credential_status) || "Not specified"}
                </p>
                <button type="button" onClick={() => openProfile(lawyer.id)}>
                  View profile
                </button>
              </article>
            ))}
          </section>

          {!result.items.length && (
            <div className="lawyer-directory__empty">
              <h3>No Delhi lawyer profiles available yet</h3>
              <p>Delhi lawyer profiles will appear here when they have been added to the directory.</p>
            </div>
          )}

          {result.has_more && (
            <div className="lawyer-directory__load-more">
              <button type="button" disabled={loadingMore} onClick={() => loadLawyers({ reset: false })}>
                {loadingMore ? "Loading…" : "Load more lawyers"}
              </button>
            </div>
          )}
        </>
      )}

      {profileLoading && <p className="lawyer-directory__message">Loading profile…</p>}

      {selected && (
        <section className="lawyer-directory__profile" aria-live="polite">
          <div className="lawyer-directory__profile-heading">
            <div>
              <p className="lawyer-directory__eyebrow">LAWYER PROFILE</p>
              <h2>{selected.full_name}</h2>
            </div>
            <button type="button" className="lawyer-directory__secondary-button" onClick={() => setSelected(null)}>
              Close profile
            </button>
          </div>
          <p><strong>Location:</strong> {locationText(selected)}</p>
          <p><strong>Specializations:</strong> {selected.specializations?.join(", ") || "Not listed"}</p>
          <p><strong>Enrollment number:</strong> {selected.enrollment_number || "Not listed"}</p>
          <p><strong>Enrollment year:</strong> {selected.enrollment_year || "Not listed"}</p>
          <p><strong>State Bar Council:</strong> {selected.state_bar_council || "Not listed"}</p>
          <p><strong>Office address:</strong> {selected.office_address || "Not listed"}</p>
          {selected.professional_phone && selected.phone_public && (
            <p><strong>Professional phone:</strong> {selected.professional_phone}</p>
          )}
          {selected.professional_email && selected.email_public && (
            <p><strong>Professional email:</strong> {selected.professional_email}</p>
          )}
          <p><strong>Credential status:</strong> {displayStatus(selected.credential_status) || "Not specified"}</p>
          <small>
            Directory information may be incomplete. Confirm a lawyer’s current enrolment and
            practice details with the relevant State Bar Council before relying on this profile.
          </small>
        </section>
      )}
    </main>
  );
}
