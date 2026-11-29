import { defineConfig } from "eslint/config";
import tseslint from "typescript-eslint";

const rawHtmlMessage = "Build DOM with createElement, textContent and setAttribute.";

export default defineConfig(
  {
    files: ["web/**/*.{ts,tsx,mts,cts,js,jsx,mjs,cjs}", "vite.config.ts"],
    languageOptions: { parserOptions: { ecmaFeatures: { jsx: true } } },
    rules: {
      "no-restricted-properties": [
        "error",
        { property: "innerHTML", message: rawHtmlMessage },
        { property: "outerHTML", message: rawHtmlMessage },
        { property: "insertAdjacentHTML", message: rawHtmlMessage },
        { object: "document", property: "write", message: rawHtmlMessage },
        { object: "document", property: "writeln", message: rawHtmlMessage },
      ],
      "no-restricted-syntax": [
        "error",
        {
          selector: "MemberExpression[object.type='MemberExpression']"
            + ":matches([object.computed=false][object.property.name='document'], [object.property.value='document'])"
            + ":matches([computed=false][property.name='write'], [computed=false][property.name='writeln'],"
            + " [property.value='write'], [property.value='writeln'])",
          message: rawHtmlMessage,
        },
      ],
    },
  },
  {
    files: ["web/**/*.{ts,tsx,mts,cts}", "vite.config.ts"],
    languageOptions: { parser: tseslint.parser },
  },
  {
    files: ["web/app/**/*.ts", "web/vocal-core/**/*.ts"],
    plugins: { "@typescript-eslint": tseslint.plugin },
    languageOptions: {
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname },
    },
    rules: {
      "@typescript-eslint/no-floating-promises": "error",
      "@typescript-eslint/no-misused-promises": "error",
      "@typescript-eslint/await-thenable": "error",
      "@typescript-eslint/switch-exhaustiveness-check": "error",
    },
  },
);
