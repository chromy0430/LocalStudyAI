# LocalStudyAI Studio — Design System

- **Visual Direction**: Gallery Stone & Archival Cobalt workbench tailored for local code, PDF, video, and manuscript study.
- **Color Tokens**:
  - Light (`[data-mode="light"]`): `#ffffff` primary reading sheet, `#f3f5f9` stone rails, `#edf1f7` subtle blocks, `#0f172a` ink, `#475569` muted slate, `#1d4ed8` archival cobalt accent.
  - Dark (`[data-mode="dark"]`): `#0f172a` reading sheet, `#090e1a` marine ink rails, `#162136` subtle blocks, `#f1f5f9` chalk ink, `#94a3b8` muted slate, `#60a5fa` sky cobalt accent.
- **Typography Discipline**:
  - Maximum 2 font families: `Pretendard` (UI, headings, prose, `tabular-nums`) and `JetBrains Mono` (source code & Markdown editors).
  - Strict 3-step body scale (`18px` `--text-heading`, `15px` `--text-body`, `13px` `--text-sm`) plus exempt navbar wordmark (`21px`) and primary `<h1>` (`clamp(1.75rem, 2.2vw, 2.125rem)`). Zero `< 13px` text.
- **Layout & Controls**:
  - Opens directly into the `100dvh` live workspace beneath a compact single-line `56px` masthead.
  - Uses connected segmented radio controls, checkboxes, `<select>`, and `1px` hairline dividers with zero decorative badges or nested card cages.
