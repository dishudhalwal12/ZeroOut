# Accessibility — WCAG 2.2 Level AA

ZeroOut is a data-dense operational dashboard. Accessibility is treated as a
correctness requirement: every chart has a text twin, every dialog manages focus, and
every interactive control is keyboard reachable.

---

## 1. Perceivable (WCAG 1.x)

| Success criterion | Implementation | Location |
|---|---|---|
| **1.1.1 Non-text content** | All 7 Recharts figures are wrapped by `AccessibleChart`, which renders the plot as `role="img"` with a descriptive `aria-label`, the visual SVG subtree inside `aria-hidden="true"` **plus `inert`** (so no Recharts element inside can receive focus — verified by the real-browser axe test), **and** a paired `.sr-only` `<table>` containing the same key figures, **plus** a compact keyboard-focusable **View data table** disclosure (`aria-expanded`/`aria-controls`) that toggles a visible copy of the table inside the chart card; risk/expiry `Badge`s pair `AlertOctagon`/`AlertTriangle`/`Clock`/`CheckCircle2` `aria-hidden` icons with their text labels (never color-only) | `frontend/src/components/UI.tsx::AccessibleChart`; used in `DashboardPage.tsx` (4 charts), `ReportsPage.tsx` (2), `FacilitiesPage.tsx` (1) |
| **1.3.1 Info and relationships** | Semantic landmarks: `<aside>`, `<nav>`, `<header>`, `<main id="main-content">` on every authenticated page, plus `<main id="main-content">` wrapping the LoginPage card. Every table cell header carries `scope="col"` (70 occurrences) and the sr-only chart tables use `scope="row"` | `layouts/DashboardLayout.tsx`, `pages/LoginPage.tsx`, `pages/*.tsx` |
| **1.4.1 Use of colour** | Risk state is never colour-only — each risk/expiry/action value also carries a text label (`Critical`, `Expired`, `Urgent redistribute`, …) | `UI.tsx::Badge`, `riskVariant`, `ExpiryPage` `ACTION_LABELS` |
| **1.4.3 Contrast (minimum)** | Body text `#0f172a` on `#ffffff` = **17.85:1**; muted text floor on white is `text-slate-600` `#475569` = **7.58:1**; brand-800 obsidian `#18181b` on white = **17.72:1**. Dark containers audited separately: sidebar subtitle `text-emerald-100` (`#d1fae5`) on `brand-900` (`#09090b`) = **17.54:1**, Sign Out `text-white` on `brand-700` hover = **14.89:1** (17.72:1 on `brand-800` by default), and the weakest dark pairing anywhere (`text-slate-300` on `bg-white/10` nav hover over `brand-900`) = **10.71:1** — zero dark-on-dark pairings remain (computed relative-luminance ratios). Verified by `git grep "text-slate-400\|text-slate-500" -- frontend/src` = **0 occurrences** (`border-slate-500` is a border colour, not text). All text pairings exceed the 4.5:1 AA threshold | `frontend/src/index.css`, `layouts/DashboardLayout.tsx`, `pages/*.tsx` |
| **1.4.11 Non-text contrast** | Input/form-control borders `slate-500` (`#64748b`) on white = **4.76:1** (56 occurrences; all on form controls except the dashed EmptyState border in `UI.tsx`; plain `border-slate-300` = 0 on form controls, one `hover:border-slate-300` card affordance in `UI.tsx`); focus rings `brand-700` (`#27272a`) on light surfaces (**14.89:1** on white, raised from `brand-600` `#7a7a85` at 4.24:1; asserted by `contrast.test.ts`); Medium risk chart fill **amber-700 `#b45309` = 5.02:1 on white** (distinct from Critical `#dc2626`, High `#0f766e`, Low `#18181b`; asserted in `contrast.test.ts`) and `emerald-300` (`#6ee7b7`) on dark surfaces (**13.05:1** on `brand-900`, **11.62:1** on `brand-800`), badges with 200-level borders on 50-level fills | `UI.tsx`, `index.css`, `layouts/DashboardLayout.tsx`, `pages/DashboardPage.tsx` |

## 2. Operable (WCAG 2.x)

| Success criterion | Implementation |
|---|---|
| **2.1.1 Keyboard** | All actions are native `<button>`, `<a>`, `<input>`, `<select>`; the previously clickable mobile backdrop `<div>` is now a `<button type="button" aria-label="Close navigation overlay">`. The mobile navigation drawer (`#primary-navigation-drawer`) is `inert` + `aria-hidden` + `max-lg:invisible` when closed on mobile (removed from tab order and the accessibility tree, not merely translated off-screen), traps Tab via the shared `useAccessibleDialog` hook when open with the background content `inert`, closes on Escape restoring focus to the toggle, and the toggle exposes `aria-expanded` / `aria-controls="primary-navigation-drawer"` |
| **2.4.1 Bypass blocks** | "Skip to main content" link, visually hidden until focused (`sr-only focus:not-sr-only`), targeting `#main-content` — present in both `DashboardLayout` and `LoginPage` |
| **2.4.3 Focus order** | Dialogs move focus inside on open and restore it to the trigger on close |
| **2.4.7 Focus visible** | Global `:focus-visible` ring in `index.css` (`2px solid #27272a`, **14.89:1** on white) **plus** explicit `focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2` on raw `<button>` elements on light surfaces (UI dismiss buttons, layout back, assistant quick prompts, login demo sign-in buttons, delete icon-buttons). Interactive elements inside dark `brand-900`/`brand-800` sidebar containers (nav links, close button, Sign Out, skip links) instead use `focus-visible:ring-emerald-300 focus-visible:ring-offset-brand-900` — emerald-300 `#6ee7b7` computes to **13.05:1** on `brand-900` (`#09090b`) and **11.62:1** on `brand-800` (`#18181b`), both well above 3:1. Shared `Button`/inputs carry `focus:ring-2` utilities |
| **2.5.3 Label in name** | Icon-only buttons carry `aria-label` (`Dismiss error`, `Dismiss notification`, `Close navigation`, `Go back`, `Delete facility {name}`, `Delete medicine {name}`, `Dispose / remove batch {batch_number}`, `Resolve alert: {title}` on AlertsPage, `Export predictions CSV report` on ReportsPage, `Reset simulated demo data` on SettingsPage); every input on UsersPage/AlertsPage/ReportsPage/SettingsPage carries an explicit `htmlFor`/`id` or `aria-label` association |

### Dialog focus management — `ConfirmDialog`

```
open  → store document.activeElement, focus the first control (Cancel — the safe
        default, so Enter can never confirm a destructive action), attach keydown listener (callback held in a ref:
        parent re-renders never re-steal focus; restore is guarded by
        `previouslyFocused?.isConnected`)
Tab   → cycle within the dialog; Shift+Tab from the first item wraps to the last
Esc   → onCancel() — unless busy/non-dismissible, in which case the shared hook
        (`useAccessibleDialog(..., { dismissible: !busy })`) swallows the key and
        the ConfirmDialog backdrop onMouseDown is likewise guarded by `if (!busy)`
close → remove listener and restore focus to the original trigger
ARIA  → role="dialog", aria-modal="true", aria-labelledby={titleId},
        aria-describedby={descriptionId} (both generated with useId)
```

Proof: `frontend/src/test/a11y.test.tsx::ConfirmDialog wires ARIA, traps focus, closes
on Escape and restores focus` and `::ConfirmDialog keeps Tab focus inside the dialog`.
The same behaviour lives in the shared `useAccessibleDialog` hook
(`frontend/src/hooks/useAccessibleDialog.ts`), also applied to the Predictions ML-compare
modal. While an async confirm action runs, `ConfirmDialog`'s `busy` prop disables both
buttons (label `Working…`), preventing double-submit, and the busy guard additionally
ignores Escape and backdrop dismissal — proved by
`frontend/src/test/ui-behaviors.test.tsx::ConfirmDialog busy guard ignores Escape,
backdrop click and Tab-trap dismissal while busy` (dismissal works again after `busy` clears).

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
| Four dashboard charts accessible | `a11y-pages.test.tsx::DashboardPage renders all four charts with role=img and sr-only twins` |
| Two report charts accessible | `pages.test.tsx::renders the Analytics & Reports page with accessible charts` |
| Loading announced | `a11y.test.tsx::LoadingSpinner is an aria-live status region` |
| Dialog ARIA + Escape + trap + restore | `a11y.test.tsx` (two dialog tests) |
| Skip link, `<main>`, keyboard backdrop | `a11y.test.tsx::DashboardLayout exposes a skip link, main landmark and keyboard backdrop` |
| Mobile drawer toggle ARIA | `a11y.test.tsx::mobile drawer toggle exposes aria-expanded and aria-controls` |
| Closed mobile drawer removed from tab order/AT | `a11y.test.tsx::closed mobile drawer is inert, aria-hidden and invisible off-screen` |
| Open mobile drawer trap + background inert + Escape restore | `a11y.test.tsx::open mobile drawer traps focus, inerts background and restores focus on Escape` |
| Login skip link + `<main>` landmark | `ui-behaviors.test.tsx::LoginPage landmark and successful sign-in` (skip link `href="#main-content"`, `role="main"` contains the Sign In button) |
| Busy dialog dismissal guard | `ui-behaviors.test.tsx::ConfirmDialog busy guard` (Escape/backdrop/Tab ignored while busy; Escape + backdrop work after `busy` clears) |
| `scope="col"` on data tables | `a11y-pages.test.tsx::ExpiryPage renders Recommended Action badges, rationale and scope=col headers` |
| Recommended Action announced as text | same test asserts the badge label and rationale text |
| Global error recovery | `lifecycle-interactions.test.tsx::ErrorBoundary renders a role=alert recovery panel (reload) when a lazy/render child throws` |
| Predictions compare modal Escape/Tab-trap/focus-restore | `shared-dialogs.test.tsx::Predictions compare modal traps focus, closes on Escape, and restores focus` |
| Cancel-first focus + busy-disabled confirm | `shared-dialogs.test.tsx::ConfirmDialog focuses Cancel first and disables confirm while busy` |
| Automated axe-core audit (no serious/critical) | `axe-audit.test.tsx` — all 16 pages run through `axe-core` in Vitest and fail on any `serious`/`critical` violation (jsdom canvas contrast rule disabled; palette contrast covered by the row below); Playwright real-Chromium axe with `color-contrast` **enabled** additionally audits 6 rendered routes (`/login`, `/`, `/predictions`, `/expiry`, `/redistribution`, `/assistant`) with zero serious/critical violations |
| WCAG 2.2 target size (SC 2.5.8) | Small `Button` (`size="sm"`) carries explicit `min-h-[32px] min-w-[32px]` and inline inventory quantity inputs carry `min-h-[32px]` — exceeding the 24×24px AA minimum; asserted in `ui-behaviors.test.tsx::WCAG 2.2 target size (SC 2.5.8)` |
| Palette contrast assertion | `contrast.test.ts` computes WCAG ratios from `tailwind.config.js`: `brand-700` >= 4.5:1 on white (focus rings), `brand-600` < 4.5:1 documented |
| Reduced motion | `frontend/src/index.css` `@media (prefers-reduced-motion: reduce)` collapses animation/transition durations and smooth scrolling |
| Dark-sidebar contrast | Computed ratios in §1.4.3 (emerald-100 on brand-900 = 17.54:1; Sign Out white on brand-700 hover = 14.89:1; weakest dark pairing slate-300 on bg-white/10 nav hover over brand-900 = 10.71:1) and §1.4.11/§2.4.7 for borders/rings (slate-500 borders 4.76:1 on white; emerald-300 dark focus rings 13.05:1 on brand-900 / 11.62:1 on brand-800) over `DashboardLayout.tsx` classes |
| Delete icon-button names | `interactions.test.tsx` Facilities/Medicines flows query buttons by their `aria-label` (`Delete facility …`, `Delete medicine …`) |

## 6. Known Scope Boundaries

- The application ships no video/audio, so WCAG 1.2 media criteria are not applicable.
- Recharts SVG internals are not individually exposed; the sr-only table is the
  conforming alternative representation (WCAG 1.1.1 permits this).
- Colour contrast was verified against the brand palette defined in
  `frontend/tailwind.config.js`; the palette is the single source of truth for any future
  re-theme.
