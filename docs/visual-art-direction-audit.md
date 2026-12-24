# DocuMind — Visual Art Direction Audit

**Date:** 2026-12-23 IST  
**Scope:** Re-direction of DocuMind's frontend from generic warm-cream/moss-green rounded SaaS template to a distinctive **Swiss-modernist technical publishing** light-mode interface.

## 1. Critique of the Previous Interface

The previous landing page (`/`) exhibited common AI-template tells:
- Two-column hero with a serif headline on the left and a rounded white feature card containing three identical rounded grey sub-cards on the right.
- Predictable warm-cream background (`#FAFAF8`) + moss-green pill CTAs (`#2F6248`) + `Newsreader` serif display cliché.
- Uniform `12px`–`16px` border radii and soft ambient shadows applied equally to unrelated elements regardless of hierarchy.
- Monospace eyebrow label above the hero headline.
- Visual decoration (rounded card stack) instead of explaining how sources flow into evidence-backed documentation.

## 2. Reference Principles (Linear, Stripe, Vercel)

| Reference | Distinctive Principles Observed | Adopted Principle for DocuMind | Pattern Avoided |
|---|---|---|---|
| **Linear** | Tight neo-grotesk hierarchy, calm monochrome chrome, crisp `1px` rules, instant scanability, minimal roundedness, purposeful density | Monochrome `#0A0B0D` primary actions, compact hairline sidebar, high-density structured tables & ledgers | Copying Linear's dark marketing theme (DocuMind stays strictly light mode) |
| **Stripe** | Technical storytelling through live annotated data/code artifacts, clear contrast between prose and real specs, surgical accent color | Full-width live **Source → Evidence → Document → Diff** artifact diagram on `/`, flat HTTP method badges, blueprint accent `#0052CC` reserved for provenance/links | Heavy marketing gradients or animated 3D meshes |
| **Vercel** | Architectural `1px` grid discipline, pure `#FFFFFF` canvas alternating with `#F5F6F7` bands, sharp `2px`–`4px` geometry, strong negative space | Grid-ruled full-width workflow bands (`01 Collect`, `02 Create`, `03 Refine`, `04 Validate`), zero fuzzy shadows, asymmetric composition | Excessively abstract geometric hero graphics unrelated to the product |

*Note: External reference sites were audited against established public design characteristics of each product without copying any layout, logo, asset, or proprietary code.*

## 3. DocuMind's New Visual Identity

- **Surface Palette (Light Mode Only):** Pure white `#FFFFFF` primary canvas, cool slate `#F5F6F7` structural bands, `#0A0B0D` obsidian ink & primary CTAs, `#4A4F57` slate body copy, `#E2E5E9` crisp `1px` hairlines, surgical `#0052CC` engineering blue strictly for citations/links/active states.
- **Semantic Status:** `#0E6F4E` (verified/indexed), `#B45309` (conflict/high), `#B91C1C` (error) — rendered as flat bordered micro-indicators, never pastel clouds.
- **Typography:** Tight neo-grotesk display & UI (`Manrope`, `-0.04em` display tracking, weights `500`/`600`/`700`), paired with `JetBrains Mono` (`tabular-nums`) for versions, HTTP methods, block IDs, and line diffs. Removed the generic `Newsreader` serif hero cliché.
- **Geometry:** Sharp architectural `4px` / `2px` radii, flat `1px` borders, zero fuzzy card shadows, zero repeated 4-card feature grids.
- **Composition:** Every workflow step (`01 Collect`, `02 Create`, `03 Refine`, `04 Validate`) uses a **different visual layout** tailored to its actual data (table, approval spec, 3-column editor slice, conflict diff ledger).
