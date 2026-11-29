import { readFileSync } from "node:fs";
import { getPropertyName } from "@eslint-community/eslint-utils";
import { defineConfig } from "eslint/config";
import tseslint from "typescript-eslint";

const rawHtmlMessage = "Build DOM with createElement, textContent and setAttribute.";
const rawHtmlSetters = ["innerHTML", "outerHTML"];
const rawHtmlProperties = [...rawHtmlSetters, "insertAdjacentHTML"];
const documentProperties = ["document", "ownerDocument", "contentDocument"];

const lifecycleBaseline = readFileSync(new URL("./web/legacy-lifecycles.txt", import.meta.url), "utf8");
const legacyFactories = lifecycleBaseline.matchAll(/^(web\/app\/[^:\s]+):(\w+) /gm);
const factorySelector = ':matches(FunctionDeclaration, VariableDeclarator[init.type=/FunctionExpression$/])[id.name=/^create.+Machine$/]';

function machineFactoryRules(exemption = "") {
  return {
    "no-restricted-syntax": ["error", {
      selector: `${factorySelector}${exemption}:not(:has(CallExpression[callee.name="createMachine"]))`,
      message: "Build lifecycle factories on createMachine from web/app/shared/machine.ts (ADR 0011).",
    }],
  };
}

const noRawHtml = {
  meta: { schema: [], messages: { rawHtml: rawHtmlMessage } },
  create(context) {
    const { sourceCode } = context;
    const services = sourceCode.parserServices;
    const checker = services.program?.getTypeChecker();

    function isDocument(receiver, method) {
      if (receiver.type === "Identifier" && receiver.name === "document") return true;
      if (documentProperties.includes(getPropertyName(receiver))) return true;
      if (!checker) return false;

      const type = checker.getNonNullableType(services.getTypeAtLocation(receiver));
      return checker.getPropertyOfType(type, method)?.declarations?.some(declaration =>
        declaration.parent.name?.text === "Document"
        && services.program.isSourceFileDefaultLibrary(declaration.getSourceFile()),
      );
    }

    return {
      MemberExpression(node) {
        const method = getPropertyName(node);
        if ((method === "write" || method === "writeln") && isDocument(node.object, method)) {
          context.report({ node, messageId: "rawHtml" });
        }
      },
      "ObjectExpression > Property"(node) {
        if (rawHtmlSetters.includes(getPropertyName(node))) {
          context.report({ node, messageId: "rawHtml" });
        }
      },
      CallExpression(node) {
        const { callee } = node;
        if (callee.type !== "MemberExpression" || callee.object.type !== "Identifier"
          || callee.object.name !== "Object" || getPropertyName(callee) !== "assign") return;
        for (const source of node.arguments.slice(1)) {
          if (source.type !== "ObjectExpression") continue;
          for (const property of source.properties) {
            if (getPropertyName(property) === "insertAdjacentHTML") {
              context.report({ node: property, messageId: "rawHtml" });
            }
          }
        }
      },
    };
  },
};

export default defineConfig(
  {
    files: ["web/**/*.{ts,tsx,mts,cts,js,jsx,mjs,cjs}", "vite.config.ts"],
    languageOptions: { parserOptions: { ecmaFeatures: { jsx: true } } },
    plugins: { frontend: { rules: { "no-raw-html": noRawHtml } } },
    rules: {
      "no-restricted-properties": [
        "error",
        ...rawHtmlProperties.map(property => ({ property, message: rawHtmlMessage })),
      ],
      "frontend/no-raw-html": "error",
    },
  },
  {
    files: ["web/**/*.{ts,tsx,mts,cts}", "vite.config.ts"],
    languageOptions: { parser: tseslint.parser },
  },
  {
    files: ["web/app/**/*.{ts,tsx,mts,cts,js,jsx,mjs,cjs}"],
    rules: machineFactoryRules(),
  },
  ...Array.from(legacyFactories, ([, file, factory]) => ({
    files: [file],
    rules: machineFactoryRules(`[id.name!="${factory}"]`),
  })),
  {
    files: ["web/app/**/*.ts", "web/vocal-core/**/*.ts"],
    // Code Connect templates import the virtual `figma` module, so tsconfig.json leaves them out.
    ignores: ["web/app/**/*.figma.ts"],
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
