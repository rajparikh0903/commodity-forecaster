import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "node_modules", "test-results", "playwright-report", "coverage"] },
  js.configs.recommended,
  tseslint.configs.strict,
  reactHooks.configs.flat.recommended,
  { languageOptions: { globals: { ...globals.browser, ...globals.node } } },
  {
    // Dates, statistics and sentences must be testable without a browser.
    files: ["src/domain/**"],
    rules: { "no-restricted-imports": ["error", { patterns: ["react", "react-*", "@tanstack/*", "**/components/**", "**/screens/**"] }] }
  }
);
