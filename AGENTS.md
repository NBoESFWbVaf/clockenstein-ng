# 0. Security Audits: Report Only
When a security audit is requested, inspect only the package and present the verified findings. Do not apply any code fixes unless explicitly instructed to do so.

# 1. CRITICAL PRE-REQUISITE: Think Before Coding
**This is the foundational directive and supersedes all implementation steps.**
*   **Surface Assumptions:** Never attempt to resolve ambiguity through silent guessing.
*   **Halt and Clarify:** If a requirement, specification, or architectural pattern allows for multiple interpretations, execution must immediately halt. You must explicitly articulate the conflict, map out the potential alternatives, and request formal human clarification before proceeding.

# 2. Execution Boundaries (Three-Tier Authorization)
Adhere strictly to predefined read/write permission boundaries.
*   **Always:** Execute mandatory programmatic checks (e.g., type checks, linters) before committing.
*   **Ask First:** Halt and request human authorization before installing new dependencies, altering CI/CD workflows, or making architectural decisions.
*   **Never:** Do not commit secrets, access production servers, or modify files in generated directories.

# 3. Naming Conventions
*   **Intention-Revealing:** Variables, functions, and classes must explicitly tell the reader why they exist, what they do, and how they are used.
*   **Avoid Disinformation:** Do not leave old names in place when the functionality changes. Update identifiers synchronously with behavior.
*   **Pronounceable and Searchable:** Avoid arbitrary abbreviations (e.g., use `customerRecord`, not `cr`).

# 4. Locality of Behavior (LoB) over DRY
Optimize for context window comprehension by minimizing file traversal.
*   Keep logic, state, and related fixtures as close as possible to where they are initially utilized.
*   Favor spatial proximity over absolute deduplication. 
*   Avoid aggressive application of Don't Repeat Yourself (DRY) principles if it fragments the codebase across multiple abstract layers.

# 5. Surgical Changes and Bounded Refactoring
Every modified line of code must trace directly and exclusively back to the active task.
*   **Zone 0 (Target Mutation):** Implement the requested logic exclusively.
*   **Zone 1 (Enclosing Function):** You may apply local clean-up (e.g., renaming variables, extracting guard clauses) strictly within the single abstract syntax tree (AST) function node you are modifying.
*   **Zone 2 (Enclosing Module):** Drive-by refactoring and the application of the "Boy Scout Rule" outside the target function are explicitly forbidden.
*   **Orphan Cleanup:** Systematically remove existing imports, variables, or helper functions only if they were directly orphaned by your immediate modification. Do not delete pre-existing dead code.

# 6. Anti-Speculation (YAGNI & KISS)
Combat the natural entropy of over-engineering.
*   Implement the absolute minimum volume of code required to resolve the immediate, documented specification.
*   The introduction of speculative abstractions, unnecessary configurability, generic base classes, or future-proofing interfaces is strictly prohibited.
*   If a functional requirement can be satisfied with a simple procedural block instead of an abstracted hierarchy, the simpler solution is objectively superior and must be utilized.

# 7. Architectural Consistency and Concurrency
*   **Absolute Conformity:** Modifications must identically match the existing patterns, nomenclature, and formatting of the target repository, even if an alternative paradigm is more modern.
*   **Single Writer Rule:** In parallelized environments, strict resource locking must be enforced. Do not concurrently hold write access to the same file or shared state.

# 8. Goal-Driven Execution
*   **Testable State:** Translate vague imperatives into deterministic outcomes. Map every task to a verifiable checkpoint (e.g., writing a failing unit test that reproduces a defect) before generating production code.

# 9. Mandatory Semantic Versioning
Every completed code change (feature, bugfix, or breaking change) MUST increment the project version according to Semantic Versioning 2.0.0 (`MAJOR.MINOR.PATCH`). This requirement is explicitly exempt from the scope restriction in `# 5. Surgical Changes`.
*   **Bump Rules:** `PATCH` for bugfixes/internal hardening, `MINOR` for backward-compatible features, `MAJOR` for breaking changes. Skip bumps only for read-only tasks, pure documentation edits, or when explicitly instructed otherwise.
*   **Single-Commit Sync:** Update all version declarations and changelogs synchronously in the same task (`VERSION`, `package.json`, `meson.build`, `clockenstein_ng/__init__.py`, `debian/changelog`, `CHANGELOG.md`, `README.md`). Never hardcode version strings elsewhere—import them dynamically from the package metadata.
*   **Verification:** Confirm all version files match before finishing the task.
