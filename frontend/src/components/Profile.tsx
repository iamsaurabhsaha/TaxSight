import { useEffect, useMemo, useState, type FormEvent } from "react";

import { formatCurrency } from "../lib/format";
import type { Dependent, TaxProfile, W2Income } from "../types";

interface ProfileProps {
  onDirty: (dirty: boolean) => void;
  profile: TaxProfile;
  busy: boolean;
  onSave: (profile: TaxProfile) => Promise<void>;
}

const FILING_STATUSES = [
  ["", "Choose a filing status"],
  ["single", "Single"],
  ["married_filing_jointly", "Married filing jointly"],
  ["married_filing_separately", "Married filing separately"],
  ["head_of_household", "Head of household"],
  ["qualifying_surviving_spouse", "Qualifying surviving spouse"],
];

const STATES = [
  "", "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN",
  "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
  "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA",
  "WA", "WV", "WI", "WY",
];

const EMPTY_W2: W2Income = {
  employer_name: "",
  employer_ein: "",
  wages: 0,
  federal_withholding: 0,
  ss_wages: 0,
  ss_tax: 0,
  medicare_wages: 0,
  medicare_tax: 0,
  state: "",
  state_wages: 0,
  state_withholding: 0,
};

const EMPTY_DEPENDENT: Dependent = {
  name: "",
  relationship: "",
  age: 0,
  ssn_last_four: "",
  months_lived_with_you: 12,
};

function cloneProfile(profile: TaxProfile): TaxProfile {
  return typeof structuredClone === "function"
    ? structuredClone(profile)
    : JSON.parse(JSON.stringify(profile)) as TaxProfile;
}

function numeric(value: string): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

export function Profile({ profile, busy, onSave, onDirty }: ProfileProps) {
  const [draft, setDraft] = useState<TaxProfile>(() => cloneProfile(profile));
  const [openSections, setOpenSections] = useState({ household: true, income: true, deductions: false, payments: false });

  useEffect(() => setDraft(cloneProfile(profile)), [profile]);

  const dirty = useMemo(() => JSON.stringify(draft) !== JSON.stringify(profile), [draft, profile]);
  useEffect(() => { onDirty(dirty); }, [dirty, onDirty]);
  const invalidDividends = draft.income.dividends.some(d => d.qualified_dividends > d.ordinary_dividends);
  const wageTotal = draft.income.w2s.reduce((total, w2) => total + w2.wages, 0);

  const updateW2 = <K extends keyof W2Income>(index: number, key: K, value: W2Income[K]) => {
    setDraft((current) => {
      const w2s = current.income.w2s.map((w2, itemIndex) => itemIndex === index ? { ...w2, [key]: value } : w2);
      return { ...current, income: { ...current.income, w2s } };
    });
  };

  const updateDependent = <K extends keyof Dependent>(index: number, key: K, value: Dependent[K]) => {
    setDraft((current) => {
      const dependents = current.personal_info.dependents.map((dependent, itemIndex) =>
        itemIndex === index ? { ...dependent, [key]: value } : dependent,
      );
      return { ...current, personal_info: { ...current.personal_info, dependents } };
    });
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy || invalidDividends) return;
    await onSave(draft);
  };

  const toggleSection = (section: keyof typeof openSections) => {
    setOpenSections((current) => ({ ...current, [section]: !current[section] }));
  };

  return (
    <form className="page-stack" onSubmit={submit}>
      <header className="page-header">
        <div>
          <p className="eyebrow">Tax profile</p>
          <h1>Your tax profile</h1>
          <p>Enter only what’s needed for an estimate. Names are optional and TaxSight never asks for a full SSN.</p>
        </div>
        <div className="profile-save-actions">
          {dirty && <span className="unsaved-label">Unsaved changes</span>}
          <button className="button button--primary" type="submit" disabled={!dirty || busy || invalidDividends}>
            {busy ? "Saving…" : "Save profile"}
          </button>
        </div>
      </header>

      <div className="profile-summary-bar">
        <div><span>Tax year</span><strong>{draft.tax_year}</strong></div>
        <div><span>W-2 wages</span><strong>{formatCurrency(wageTotal)}</strong></div>
        <div><span>Income sources</span><strong>{draft.income.w2s.length + draft.income.interest.length + draft.income.dividends.length
            + draft.income.self_employment.length + draft.income.capital_gains.length + draft.income.retirement.length
            + draft.income.rental.length + Number(draft.income.other_income !== 0)}</strong></div>
        <div><span>Dependents</span><strong>{draft.personal_info.dependents.length}</strong></div>
      </div>

      <section className="profile-section">
        <button className="profile-section__toggle" type="button" onClick={() => toggleSection("household")} aria-expanded={openSections.household}>
          <span className="profile-section__number">01</span>
          <span><strong>Household basics</strong><small>Filing status, residence, and dependents</small></span>
          <span aria-hidden="true">{openSections.household ? "−" : "+"}</span>
        </button>
        {openSections.household && (
          <div className="profile-section__body">
            <div className="form-grid form-grid--three">
              <label>
                <span>First name <em>optional</em></span>
                <input
                  value={draft.personal_info.first_name}
                  maxLength={80}
                  autoComplete="off"
                  onChange={(event) => setDraft((current) => ({
                    ...current,
                    personal_info: { ...current.personal_info, first_name: event.target.value },
                  }))}
                />
              </label>
              <label>
                <span>Age at year end</span>
                <input
                  type="number"
                  min="0"
                  max="120"
                  value={draft.personal_info.age || ""}
                  onChange={(event) => setDraft((current) => ({
                    ...current,
                    personal_info: { ...current.personal_info, age: numeric(event.target.value) },
                  }))}
                />
              </label>
              <label>
                <span>State of residence</span>
                <select
                  value={draft.personal_info.state_of_residence}
                  onChange={(event) => setDraft((current) => ({
                    ...current,
                    personal_info: { ...current.personal_info, state_of_residence: event.target.value },
                  }))}
                >
                  {STATES.map((state) => <option key={state || "blank"} value={state}>{state || "Choose state"}</option>)}
                </select>
              </label>
              <label className="form-grid__wide">
                <span>Filing status</span>
                <select
                  value={draft.personal_info.filing_status}
                  onChange={(event) => setDraft((current) => ({
                    ...current,
                    personal_info: { ...current.personal_info, filing_status: event.target.value },
                  }))}
                >
                  {FILING_STATUSES.map(([value, label]) => <option key={value || "blank"} value={value}>{label}</option>)}
                </select>
                <small>TaxSight uses this answer throughout the calculation. Review it carefully.</small>
              </label>
            </div>

            <div className="subsection-heading">
              <div><h3>Dependents</h3><p>Add only people you expect to claim on this return.</p></div>
              <button
                className="button button--small button--secondary"
                type="button"
                onClick={() => setDraft((current) => ({
                  ...current,
                  personal_info: {
                    ...current.personal_info,
                    dependents: [...current.personal_info.dependents, { ...EMPTY_DEPENDENT }],
                  },
                }))}
              >
                + Add dependent
              </button>
            </div>
            {draft.personal_info.dependents.length === 0 ? (
              <p className="inline-empty">No dependents added.</p>
            ) : (
              <div className="repeat-list">
                {draft.personal_info.dependents.map((dependent, index) => (
                  <div className="repeat-card" key={`dependent-${index}`}>
                    <div className="repeat-card__heading">
                      <strong>Dependent {index + 1}</strong>
                      <button
                        className="text-button text-button--danger"
                        type="button"
                        onClick={() => setDraft((current) => ({
                          ...current,
                          personal_info: {
                            ...current.personal_info,
                            dependents: current.personal_info.dependents.filter((_, itemIndex) => itemIndex !== index),
                          },
                        }))}
                      >
                        Remove
                      </button>
                    </div>
                    <div className="form-grid form-grid--four">
                      <label><span>Name <em>optional</em></span><input value={dependent.name} onChange={(event) => updateDependent(index, "name", event.target.value)} /></label>
                      <label><span>Relationship</span><input value={dependent.relationship} placeholder="Child, parent…" onChange={(event) => updateDependent(index, "relationship", event.target.value)} /></label>
                      <label><span>Age at year end</span><input type="number" min="0" max="120" value={dependent.age || ""} onChange={(event) => updateDependent(index, "age", numeric(event.target.value))} /></label>
                      <label><span>Months lived with you</span><input type="number" min="0" max="12" value={dependent.months_lived_with_you} onChange={(event) => updateDependent(index, "months_lived_with_you", numeric(event.target.value))} /></label>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </section>

      <section className="profile-section">
        <button className="profile-section__toggle" type="button" onClick={() => toggleSection("income")} aria-expanded={openSections.income}>
          <span className="profile-section__number">02</span>
          <span><strong>Income</strong><small>W-2 wages, interest, dividends, and other income</small></span>
          <span aria-hidden="true">{openSections.income ? "−" : "+"}</span>
        </button>
        {openSections.income && (
          <div className="profile-section__body">
            <div className="subsection-heading">
              <div><h3>W-2 wages</h3><p>Enter Box 1 wages and the withholding shown on each W-2.</p></div>
              <button
                className="button button--small button--secondary"
                type="button"
                onClick={() => setDraft((current) => ({
                  ...current,
                  income: { ...current.income, w2s: [...current.income.w2s, { ...EMPTY_W2 }] },
                }))}
              >
                + Add W-2
              </button>
            </div>
            {draft.income.w2s.length === 0 ? (
              <p className="inline-empty">No W-2 income added yet.</p>
            ) : (
              <div className="repeat-list">
                {draft.income.w2s.map((w2, index) => (
                  <div className="repeat-card" key={`w2-${index}`}>
                    <div className="repeat-card__heading">
                      <strong>{w2.employer_name || `W-2 ${index + 1}`}</strong>
                      <button
                        className="text-button text-button--danger"
                        type="button"
                        onClick={() => setDraft((current) => ({
                          ...current,
                          income: { ...current.income, w2s: current.income.w2s.filter((_, itemIndex) => itemIndex !== index) },
                        }))}
                      >
                        Remove
                      </button>
                    </div>
                    <div className="form-grid form-grid--four">
                      <label className="form-grid__span-two"><span>Employer name</span><input value={w2.employer_name} onChange={(event) => updateW2(index, "employer_name", event.target.value)} /></label>
                      <label><span>Wages · Box 1</span><span className="money-input"><b>$</b><input type="number" min="0" step="0.01" value={w2.wages || ""} onChange={(event) => updateW2(index, "wages", numeric(event.target.value))} /></span></label>
                      <label><span>Federal withheld · Box 2</span><span className="money-input"><b>$</b><input type="number" min="0" step="0.01" value={w2.federal_withholding || ""} onChange={(event) => updateW2(index, "federal_withholding", numeric(event.target.value))} /></span></label>
                      <label><span>State</span><select value={w2.state} onChange={(event) => updateW2(index, "state", event.target.value)}>{STATES.map((state) => <option key={state || "blank"} value={state}>{state || "Choose"}</option>)}</select></label>
                      <label><span>State wages · Box 16</span><span className="money-input"><b>$</b><input type="number" min="0" step="0.01" value={w2.state_wages || ""} onChange={(event) => updateW2(index, "state_wages", numeric(event.target.value))} /></span></label>
                      <label><span>State withheld · Box 17</span><span className="money-input"><b>$</b><input type="number" min="0" step="0.01" value={w2.state_withholding || ""} onChange={(event) => updateW2(index, "state_withholding", numeric(event.target.value))} /></span></label>
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div className="subsection-heading subsection-heading--divider">
              <h3>Interest · 1099-INT</h3>
              <button className="button button--small button--secondary" type="button" onClick={() => setDraft(current => ({
                ...current, income: {...current.income, interest: [...current.income.interest, {payer_name:"",amount:0,is_tax_exempt:false}]}
              }))}>+ Add interest</button>
            </div>
            {draft.income.interest.map((item, i) => {
              const change = (fields: Partial<typeof item> | null) => setDraft(current => ({
                ...current, income: {...current.income, interest: fields === null ? current.income.interest.filter((_, j) => j !== i)
                  : current.income.interest.map((row, j) => j === i ? {...row, ...fields} : row)}
              }));
              return <div className="repeat-card form-grid form-grid--four" key={i}>
                <label><span>Interest payer {i+1}</span><input value={item.payer_name} onChange={e => change({payer_name:e.target.value})} /></label>
                <label><span>Interest amount</span><input type="number" min="0" step="0.01" value={item.amount || ""} onChange={e => change({amount:numeric(e.target.value)})} /></label>
                <label><span>Type</span><select value={item.is_tax_exempt ? "exempt" : "taxable"} onChange={e => change({is_tax_exempt:e.target.value === "exempt"})}>
                  <option value="taxable">Taxable</option><option value="exempt">Tax-exempt</option></select></label>
                <button className="text-button text-button--danger" type="button" onClick={() => change(null)}>Remove interest</button>
              </div>;
            })}
            <div className="subsection-heading subsection-heading--divider">
              <h3>Dividends · 1099-DIV</h3>
              <button className="button button--small button--secondary" type="button" onClick={() => setDraft(current => ({
                ...current, income: {...current.income, dividends: [...current.income.dividends, {payer_name:"",ordinary_dividends:0,qualified_dividends:0}]}
              }))}>+ Add dividends</button>
            </div>
            {draft.income.dividends.map((item, i) => {
              const change = (fields: Partial<typeof item> | null) => setDraft(current => ({
                ...current, income: {...current.income, dividends: fields === null ? current.income.dividends.filter((_, j) => j !== i)
                  : current.income.dividends.map((row, j) => j === i ? {...row, ...fields} : row)}
              }));
              return <div className="repeat-card form-grid form-grid--four" key={i}>
                <label><span>Dividend payer {i+1}</span><input value={item.payer_name} onChange={e => change({payer_name:e.target.value})} /></label>
                <label><span>Ordinary · Box 1a</span><input type="number" min="0" step="0.01" value={item.ordinary_dividends || ""} onChange={e => change({ordinary_dividends:numeric(e.target.value)})} /></label>
                <label><span>Qualified · Box 1b</span><input type="number" min="0" step="0.01" value={item.qualified_dividends || ""} onChange={e => change({qualified_dividends:numeric(e.target.value)})} /></label>
                <button className="text-button text-button--danger" type="button" onClick={() => change(null)}>Remove dividends</button>
              </div>;
            })}
            {invalidDividends && <p role="alert">Qualified dividends cannot exceed ordinary dividends for the same payer.</p>}
            <div className="subsection-heading subsection-heading--divider">
              <div><h3>Self-employment</h3><p>Enter gross receipts and eligible business expenses separately.</p></div>
              <button className="button button--small button--secondary" type="button" onClick={() => setDraft(current => ({
                ...current, income: {...current.income, self_employment: [...current.income.self_employment, {business_name:"",gross_income:0,expenses:0}]}
              }))}>+ Add business</button>
            </div>
            {draft.income.self_employment.map((item, i) => {
              const change = (fields: Partial<typeof item> | null) => setDraft(current => ({
                ...current, income: {...current.income, self_employment: fields === null ? current.income.self_employment.filter((_, j) => j !== i)
                  : current.income.self_employment.map((row, j) => j === i ? {...row, ...fields} : row)}
              }));
              return <div className="repeat-card form-grid form-grid--four" key={i}>
                <label><span>Business {i+1}</span><input value={item.business_name} onChange={e => change({business_name:e.target.value})} /></label>
                <label><span>Gross receipts</span><input type="number" min="0" step="0.01" value={item.gross_income || ""} onChange={e => change({gross_income:numeric(e.target.value)})} /></label>
                <label><span>Expenses</span><input type="number" min="0" step="0.01" value={item.expenses || ""} onChange={e => change({expenses:numeric(e.target.value)})} /></label>
                <button className="text-button text-button--danger" type="button" onClick={() => change(null)}>Remove business</button>
              </div>;
            })}
            <div className="subsection-heading subsection-heading--divider"><h3>Other income</h3></div>
            <div className="form-grid form-grid--three">
              <label>
                <span>Other income</span>
                <span className="money-input"><b>$</b><input type="number" step="0.01" value={draft.income.other_income || ""} onChange={(event) => setDraft((current) => ({ ...current, income: { ...current.income, other_income: numeric(event.target.value) } }))} /></span>
                <small>Produces a limited-estimate warning</small>
              </label>
              <label className="form-grid__span-two">
                <span>Other income description</span>
                <input value={draft.income.other_income_description} onChange={(event) => setDraft((current) => ({ ...current, income: { ...current.income, other_income_description: event.target.value } }))} />
              </label>
            </div>
          </div>
        )}
      </section>

      <section className="profile-section">
        <button className="profile-section__toggle" type="button" onClick={() => toggleSection("deductions")} aria-expanded={openSections.deductions}>
          <span className="profile-section__number">03</span>
          <span><strong>Adjustments & deductions</strong><small>Contributions, student loan interest, and deduction preference</small></span>
          <span aria-hidden="true">{openSections.deductions ? "−" : "+"}</span>
        </button>
        {openSections.deductions && (
          <div className="profile-section__body">
            <div className="form-grid form-grid--three">
              <label><span>Traditional IRA contributions</span><span className="money-input"><b>$</b><input type="number" min="0" step="0.01" value={draft.adjustments.ira_contributions || ""} onChange={(event) => setDraft((current) => ({ ...current, adjustments: { ...current.adjustments, ira_contributions: numeric(event.target.value) } }))} /></span></label>
              <label><span>Personal HSA contributions (exclude pre-tax payroll)</span><span className="money-input"><b>$</b><input type="number" min="0" step="0.01" value={draft.adjustments.hsa_contributions || ""} onChange={(event) => setDraft((current) => ({ ...current, adjustments: { ...current.adjustments, hsa_contributions: numeric(event.target.value) } }))} /></span></label>
              <label><span>Student loan interest</span><span className="money-input"><b>$</b><input type="number" min="0" step="0.01" value={draft.adjustments.student_loan_interest || ""} onChange={(event) => setDraft((current) => ({ ...current, adjustments: { ...current.adjustments, student_loan_interest: numeric(event.target.value) } }))} /></span></label>
              {(["educator_expenses", "self_employment_health_insurance"] as const).map(key =>
                <label key={key}><span>{key === "educator_expenses" ? "Educator expenses" : "Self-employed health insurance"}</span>
                  <input type="number" min="0" step="0.01" value={draft.adjustments[key] || ""}
                    onChange={e => setDraft({...draft, adjustments:{...draft.adjustments,[key]:numeric(e.target.value)}})} />
                </label>)}
              <label className="form-grid__wide">
                <span>Deduction method</span>
                <select
                  value={draft.use_itemized == null ? "auto" : draft.use_itemized ? "itemized" : "standard"}
                  onChange={(event) => setDraft((current) => ({
                    ...current,
                    use_itemized: event.target.value === "auto" ? null : event.target.value === "itemized",
                  }))}
                >
                  <option value="auto">Let TaxSight compare</option>
                  <option value="standard">Use standard deduction</option>
                  <option value="itemized">Use itemized deductions</option>
                </select>
                <small>Itemized deductions currently produce a limited-estimate warning.</small>
              </label>
            </div>
            {(draft.use_itemized !== false || Object.values(draft.itemized_deductions).some((value) => value > 0)) && (
              <div className="itemized-fields">
                <div className="subsection-heading subsection-heading--divider"><div><h3>Itemized amounts</h3><p>Use your verified annual totals.</p></div></div>
                <div className="form-grid form-grid--three">
                  {[
                    ["medical_expenses", "Medical expenses"],
                    ["state_local_taxes", "State and local taxes"],
                    ["mortgage_interest", "Mortgage interest"],
                    ["charitable_cash", "Cash donations"],
                    ["charitable_noncash", "Non-cash donations"],
                    ["other_deductions", "Other deductions"],
                  ].map(([key, label]) => (
                    <label key={key}><span>{label}</span><span className="money-input"><b>$</b><input
                      type="number"
                      min="0"
                      step="0.01"
                      value={draft.itemized_deductions[key as keyof TaxProfile["itemized_deductions"]] || ""}
                      onChange={(event) => setDraft((current) => ({
                        ...current,
                        itemized_deductions: { ...current.itemized_deductions, [key]: numeric(event.target.value) },
                      }))}
                    /></span></label>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      <section className="profile-section">
        <button className="profile-section__toggle" type="button" onClick={() => toggleSection("payments")} aria-expanded={openSections.payments}>
          <span className="profile-section__number">04</span>
          <span><strong>Payments & withholding</strong><small>Amounts already paid toward the year</small></span>
          <span aria-hidden="true">{openSections.payments ? "−" : "+"}</span>
        </button>
        {openSections.payments && (
          <div className="profile-section__body">
            {(draft.income.w2s.length > 0 || profile.income.w2s.length > 0) &&
              <p>Automatic W-2 totals · Federal {formatCurrency(draft.income.w2s.reduce((n,w) => n+w.federal_withholding,0),2)}
                {" · "}State {formatCurrency(draft.income.w2s.reduce((n,w) => n+w.state_withholding,0),2)}. Edit the W-2 above to change withholding.</p>}
            <div className="form-grid form-grid--four">
              {[
                ...(draft.income.w2s.length || profile.income.w2s.length ? [] : [
                  ["federal_withholding", "Federal withholding · W-2"],
                  ["state_withholding", "State withholding · W-2"],
                ]),
                ["other_federal_withholding", "Other federal withholding · 1099"],
                ["other_state_withholding", "Other state withholding · 1099"],
                ["estimated_federal_payments", "Estimated federal payments"],
                ["estimated_state_payments", "Estimated state payments"],
              ].map(([key, label]) => (
                <label key={key}><span>{label}</span><span className="money-input"><b>$</b><input
                  type="number"
                  min="0"
                  step="0.01"
                  value={draft.payments[key as keyof TaxProfile["payments"]] || ""}
                  onChange={(event) => setDraft((current) => ({
                    ...current,
                    payments: { ...current.payments, [key]: numeric(event.target.value) },
                  }))}
                /></span></label>
              ))}
            </div>
            <div className="review-notice review-notice--neutral">
              <span aria-hidden="true">i</span>
              <p>Accepted documents update these amounts automatically. Verify that the totals include every form before calculating.</p>
            </div>
          </div>
        )}
      </section>

      {dirty && (
        <div className="sticky-save-bar">
          <span>You have unsaved profile changes.</span>
          <button className="button button--primary" type="submit" disabled={busy || invalidDividends}>{busy ? "Saving…" : "Save profile"}</button>
        </div>
      )}
    </form>
  );
}
