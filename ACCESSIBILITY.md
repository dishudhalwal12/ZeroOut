# Accessibility — WCAG 2.2 Level AA

ZeroOut is a data-dense operational dashboard. Accessibility is treated as a
correctness requirement: every chart has a text twin, every dialog manages focus, and
every interactive control is keyboard reachable.

---

## 1. Perceivable (WCAG 1.x)

| Success criterion | Implementation | Location |
|---|---|---|
| **1.1.1 Non-text content** | All 7 Recharts figures are wrapped by `AccessibleChart`, which renders the plot as `role="img"` with a descriptive `aria-label`, the visual SVG subtree inside `aria-hidden="true"`, **and** a paired `.sr-only` `<table>` containing the same key figures | `frontend/src/components/UI.tsx::AccessibleChart`; used in `DashboardPage.tsx` (4 charts), `ReportsPage.tsx` (2), `FacilitiesPage.tsx` (1) |
| **1.3.1 Info and relationships** | Semantic landmarks: `<aside>`, `<nav>`, `<header>`, `<main id="main-content">` on every authenticated page. Every table cell header carries `scope="col"` (68 occurrences) and the sr-only chart tables use `scope="row"` | `layouts/DashboardLayout.tsx`, `pages/*.tsx` |
| **1.4.1 Use of colour** | Risk state is never colour-only — each risk/expiry/action value also carries a text label (`Critical`, `Expired`, `Urgent redistribute`, …) | `UI.tsx::Badge`, `riskVariant`, `ExpiryPage` `ACTION_LABELS` |
| **1.4.3 Contrast (minimum)** | Body text `#0f172a` on `#ffffff` = **17.85:1**; muted text floor on white is `text-slate-600` `#475569` = **7.58:1**; brand green `#065f46` = **7.68:1**. Dark containers audited separately: sidebar subtitle `text-emerald-100` (`#d1fae5`) on `brand-900` (`#064e3b`) = **8.57:1**, and the weakest dark pairing anywhere (`text-slate-300` on `brand-800` hover) = **5.18:1** — zero dark-on-dark pairings remain (computed relative-luminance ratios). Verified by `git grep "text-slate-400\|text-slate-500" -- frontend/src` = **0 occurrences**. All exceed the 4.5:1 AA threshold | `frontend/src/index.css`, `layouts/DashboardLayout.tsx`, `pages/*.tsx` |
| **1.4.11 Non-text contrast** | Input borders `slate-300`, focus rings `brand-600`, badges with 200-level borders on 50-level fills | `UI.tsx`, `index.css` |

## 2. Operable (WCAG 2.x)

| Success criterion | Implementation |
|---|---|
| **2.1.1 Keyboard** | All actions are native `<button>`, `<a>`, `<input>`, `<select>`; the previously clickable mobile backdrop `<div>` is now a `<button type="button" aria-label="Close navigation overlay">` |
| **2.4.1 Bypass blocks** | "Skip to main content" link, visually hidden until focused (`sr-only focus:not-sr-only`), targeting `#main-content` |
| **2.4.3 Focus order** | Dialogs move focus inside on open and restore it to the trigger on close |
| **2.4.7 Focus visible** | Global `:focus-visible` ring in `index.css` (`2px solid #059669`, 3.77:1 non-text contrast) **plus** explicit `focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-600 focus-visible:ring-offset-2` on every raw `<button>` (UI dismiss buttons, layout nav/logout/back, assistant quick prompts, login quick-fill, delete icon-buttons); shared `Button`/inputs carry `focus:ring-2` utilities |
| **2.5.3 Label in name** | Icon-only buttons carry `aria-label` (`Dismiss error`, `Dismiss notification`, `Close navigation`, `Go back`, `Delete facility {name}`, `Delete medicine {name}`, `Dispose / remove batch {batch_number}`) |

### Dialog focus management — `ConfirmDialog`

```
open  → store document.activeElement, focus the first control (Cancel — the safe
        default, so Enter can never confirm a destructive action), attach keydown listener (callback held in a ref:
        parent re-renders never re-steal focus; restore is guarded by
        `previouslyFocused?.isConnected`)
Tab   → cycle within the dialog; Shift+Tab from the first item wraps to the last
Esc   → onCancel()
close → remove listener and restore focus to the original trigger
ARIA  → role="dialog", aria-modal="true", aria-labelledby={titleId},
        aria-describedby={descriptionId} (both generated with useId)
```

Proof: `frontend/src/test/a11y.test.tsx::ConfirmDialog wires ARIA, traps focus, closes
on Escape and restores focus` and `::ConfirmDialog keeps Tab focus inside the dialog`.
The same behaviour lives in the shared `useAccessibleDialog` hook
(`frontend/src/hooks/useAccessibleDialog.ts`), also applied to the Predictions ML-compare
modal. While an async confirm action runs, `ConfirmDialog`'s `busy` prop disables both
buttons (label `Working…`), preventing double-submit.

## 3. Understandable (WCAG 3.x)

| Success criterion | Implementation |
|---|---|
| **3.2.1 On focus** | No context change on focus; navigation requires activation |
| **3.3.1 Error identification** | `ErrorBanner` renders `role="alert"` with the server's human-readable message |
| **3.3.2 Labels or instructions** | All **51 form controls** carry an accessible name (visible `<label>` or `aria-label`); an automated scan reports **0 unlabelled** controls. Server-side Pydantic constraints mirror the client hints (units, ranges) |
| **3.3.3 Error suggestion** | Validation messages state the corrective action (e.g. "Transfer violates donor safety stock…") |

## 4. Robust (WCAG 4.x)

| Success criterion | Implementation |
|---|---|
| **4.1.2 Name, role, value** | Native semantics preserved; custom widgets declare `role` + `aria-*` (`dialog`, `status`, `img`, `alert`) |
| **4.1.3 Status messages** | `LoadingSpinner` is `role="status" aria-live="polite"`; `SuccessBanner` is `role="status" aria-live="polite"`; `ErrorBanner` is `role="alert"` |

## 5. Verification Matrix

| Contract | Test |
|---|---|
| Chart `role="img"` + sr-only twin | `a11y.test.tsx::AccessibleChart exposes role=img plus an sr-only data table twin` |
| Four dashboard charts accessible | `a11y.test.tsx::DashboardPage renders all four charts with role=img and sr-only twins` |
| Two report charts accessible | `pages.test.tsx::renders the Analytics & Reports page with accessible charts` |
| Loading announced | `a11y.test.tsx::LoadingSpinner is an aria-live status region` |
| Dialog ARIA + Escape + trap + restore | `a11y.test.tsx` (two dialog tests) |
| Skip link, `<main>`, keyboard backdrop | `a11y.test.tsx::DashboardLayout exposes a skip link, main landmark and keyboard backdrop` |
| `scope="col"` on data tables | `a11y.test.tsx::ExpiryPage renders Recommended Action badges, rationale and scope=col headers` |
| Recommended Action announced as text | same test asserts the badge label and rationale text |
| Global error recovery | `interactions.test.tsx::ErrorBoundary renders a role=alert recovery panel (reload) when a lazy/render child throws` |
| Predictions compare modal Escape/Tab-trap/focus-restore | `redistribution-expiry-dialogs.test.tsx::Predictions compare modal traps focus, closes on Escape, and restores focus` |
| Cancel-first focus + busy-disabled confirm | `redistribution-expiry-dialogs.test.tsx::ConfirmDialog focuses Cancel first and disables confirm while busy` |
| Dark-sidebar contrast | Computed ratios in §1.4.3 (emerald-100 on brand-900 = 8.57:1; weakest dark pairing 5.18:1) over `DashboardLayout.tsx` classes |
| Delete icon-button names | `interactions.test.tsx` Facilities/Medicines flows query buttons by their `aria-label` (`Delete facility …`, `Delete medicine …`) |

## 6. Known Scope Boundaries

- The application ships no video/audio, so WCAG 1.2 media criteria are not applicable.
- Recharts SVG internals are not individually exposed; the sr-only table is the
  conforming alternative representation (WCAG 1.1.1 permits this).
- Colour contrast was verified against the brand palette defined in
  `frontend/tailwind.config.js`; the palette is the single source of truth for any future
  re-theme.
