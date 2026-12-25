import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { findVariable, getPropertyName } from '@eslint-community/eslint-utils';
import { defineConfig } from 'eslint/config';
import tseslint from 'typescript-eslint';

const rawHtmlMessage = 'Build DOM with createElement, textContent and setAttribute.';
const rawHtmlSetters = ['innerHTML', 'outerHTML'];
const rawHtmlProperties = [...rawHtmlSetters, 'insertAdjacentHTML'];
const documentProperties = ['document', 'ownerDocument', 'contentDocument'];

const lifecycleBaseline = readFileSync(
  new URL('./web/legacy-lifecycles.txt', import.meta.url),
  'utf8'
);
const legacyLifecycles = [...lifecycleBaseline.matchAll(/^(web\/app\/[^:\s]+)(?::(\w+))? /gm)];
const appFiles = ['web/app/**/*.{ts,tsx,mts,cts,js,jsx,mjs,cjs}'];
const noDoubleCast = {
  selector: 'TSAsExpression > TSAsExpression[typeAnnotation.type="TSUnknownKeyword"]',
  message:
    'Avoid double-casting through unknown; narrow the value or document an interop boundary.',
};
const noParsedJsonCast = {
  // The call sits under the cast directly, or inside one `??`, `||`, `&&`, `await` or `!`.
  selector: ['', ' > :matches(LogicalExpression, AwaitExpression, TSNonNullExpression).expression']
    .map(
      (wrapper) =>
        `:matches(TSAsExpression, TSTypeAssertion)[typeAnnotation.type!="TSUnknownKeyword"]${wrapper} > CallExpression[callee.object.name="JSON"][callee.property.name="parse"]`
    )
    .join(', '),
  message:
    'Assign parsed JSON to an unknown variable and validate it before narrowing; a cast checks nothing at run time.',
};
const factorySelector =
  ':matches(FunctionDeclaration, VariableDeclarator[init.type=/FunctionExpression$/])[id.name=/^create.+Machine$/]';
const sharedMachineModule = resolve(import.meta.dirname, 'web/app/shared/machine');

const requireMachineFactory = {
  meta: {
    schema: [{ type: 'string' }],
    messages: {
      useMachine:
        'Build lifecycle factories on createMachine from web/app/shared/machine.ts (ADR 0011).',
    },
  },
  create(context) {
    const { sourceCode } = context;
    const [exemptFactory] = context.options;
    const unchecked = new Map();
    return {
      [factorySelector](node) {
        if (node.id.name !== exemptFactory) {
          unchecked.set(node.type === 'VariableDeclarator' ? node.init : node, node);
        }
      },
      CallExpression(node) {
        if (!unchecked.size || node.callee.type !== 'Identifier') return;
        const ancestors = sourceCode.getAncestors(node);
        if (!ancestors.some((ancestor) => unchecked.has(ancestor))) return;

        const binding = findVariable(sourceCode.getScope(node), node.callee)?.defs[0];
        if (
          binding?.type !== 'ImportBinding' ||
          binding.node.type !== 'ImportSpecifier' ||
          binding.node.imported.name !== 'createMachine'
        )
          return;

        const specifier = binding.parent.source.value;
        if (!/^\.\.?\//.test(specifier)) return;
        const importedModule = resolve(dirname(context.physicalFilename), specifier);
        if (
          importedModule === sharedMachineModule ||
          importedModule === `${sharedMachineModule}.ts`
        ) {
          for (const ancestor of ancestors) unchecked.delete(ancestor);
        }
      },
      'Program:exit'() {
        for (const node of unchecked.values()) context.report({ node, messageId: 'useMachine' });
      },
    };
  },
};

// Nested callbacks within a handler share its transition of the captured binding.
function handlerScope(reference, owner) {
  let scope = reference.from.variableScope;
  if (scope === owner) return null;
  while (scope.upper.variableScope !== owner) scope = scope.upper.variableScope;
  return scope;
}

function controlsBranch(identifier) {
  let expression = identifier;
  while (
    expression.parent.type === 'LogicalExpression' ||
    (expression.parent.type === 'UnaryExpression' && expression.parent.operator === '!')
  ) {
    expression = expression.parent;
  }
  return expression.parent.test === expression;
}

const noImplicitLifecycle = {
  meta: {
    schema: [],
    messages: { useMachine: "Move the transitions for '{{name}}' into createMachine (ADR 0011)." },
  },
  create(context) {
    return {
      'VariableDeclaration[kind=/^(let|var)$/] > VariableDeclarator[id.type="Identifier"]'(node) {
        const [variable] = context.sourceCode.getDeclaredVariables(node);
        if (!variable) return;
        const writes = [];
        const branchingHandlers = new Set();
        for (const reference of variable.references) {
          const handler = handlerScope(reference, variable.scope.variableScope);
          if (!handler) continue;
          const expression = reference.writeExpr;
          if (
            reference.isWrite() &&
            reference.identifier.parent.operator === '=' &&
            expression?.type === 'Literal' &&
            (typeof expression.value === 'string' || typeof expression.value === 'boolean')
          ) {
            writes.push({ handler, value: expression.value });
          }
          if (reference.isRead() && controlsBranch(reference.identifier))
            branchingHandlers.add(handler);
        }

        const branchingReader = [...branchingHandlers].some(
          (handler) => !writes.some((write) => write.handler === handler)
        );
        const handRolled = writes.some((first, index) =>
          writes
            .slice(index + 1)
            .some(
              (second) =>
                first.handler !== second.handler &&
                first.value !== second.value &&
                typeof first.value === typeof second.value &&
                (typeof first.value === 'string' ||
                  branchingReader ||
                  (branchingHandlers.has(first.handler) && branchingHandlers.has(second.handler)))
            )
        );
        if (handRolled)
          context.report({ node: node.id, messageId: 'useMachine', data: { name: node.id.name } });
      },
    };
  },
};

const noRawHtml = {
  meta: { schema: [], messages: { rawHtml: rawHtmlMessage } },
  create(context) {
    const { sourceCode } = context;
    const services = sourceCode.parserServices;
    const checker = services.program?.getTypeChecker();

    function isDocument(receiver, method) {
      if (receiver.type === 'Identifier' && receiver.name === 'document') return true;
      if (documentProperties.includes(getPropertyName(receiver))) return true;
      if (!checker) return false;

      const type = checker.getNonNullableType(services.getTypeAtLocation(receiver));
      return checker
        .getPropertyOfType(type, method)
        ?.declarations?.some(
          (declaration) =>
            declaration.parent.name?.text === 'Document' &&
            services.program.isSourceFileDefaultLibrary(declaration.getSourceFile())
        );
    }

    return {
      MemberExpression(node) {
        const method = getPropertyName(node);
        if ((method === 'write' || method === 'writeln') && isDocument(node.object, method)) {
          context.report({ node, messageId: 'rawHtml' });
        }
      },
      'ObjectExpression > Property'(node) {
        if (rawHtmlSetters.includes(getPropertyName(node))) {
          context.report({ node, messageId: 'rawHtml' });
        }
      },
      CallExpression(node) {
        const { callee } = node;
        if (
          callee.type !== 'MemberExpression' ||
          callee.object.type !== 'Identifier' ||
          callee.object.name !== 'Object' ||
          getPropertyName(callee) !== 'assign'
        )
          return;
        for (const source of node.arguments.slice(1)) {
          if (source.type !== 'ObjectExpression') continue;
          for (const property of source.properties) {
            if (getPropertyName(property) === 'insertAdjacentHTML') {
              context.report({ node: property, messageId: 'rawHtml' });
            }
          }
        }
      },
    };
  },
};

export default defineConfig(
  {
    files: ['web/**/*.{ts,tsx,mts,cts,js,jsx,mjs,cjs}', 'vite.config.ts'],
    languageOptions: { parserOptions: { ecmaFeatures: { jsx: true } } },
    plugins: {
      frontend: {
        rules: {
          'no-raw-html': noRawHtml,
          'no-implicit-lifecycle': noImplicitLifecycle,
          'require-machine-factory': requireMachineFactory,
        },
      },
    },
    rules: {
      'no-var': 'error',
      'prefer-const': 'error',
      'no-restricted-properties': [
        'error',
        ...rawHtmlProperties.map((property) => ({ property, message: rawHtmlMessage })),
      ],
      'frontend/no-raw-html': 'error',
    },
  },
  {
    // generate.mjs writes this bundle with Ajv and esbuild; its declarations are theirs.
    files: ['web/app/application/validators.js'],
    rules: { 'no-var': 'off', 'prefer-const': 'off' },
  },
  {
    files: ['web/**/*.{ts,tsx,mts,cts}', 'vite.config.ts'],
    languageOptions: { parser: tseslint.parser },
    rules: { 'no-restricted-syntax': ['error', noParsedJsonCast] },
  },
  {
    files: appFiles,
    rules: { 'frontend/require-machine-factory': 'error' },
  },
  {
    files: appFiles,
    ignores: legacyLifecycles.map(([, file]) => file),
    rules: { 'frontend/no-implicit-lifecycle': 'error' },
  },
  ...legacyLifecycles
    .filter(([, , factory]) => factory)
    .map(([, file, factory]) => ({
      files: [file],
      rules: { 'frontend/require-machine-factory': ['error', factory] },
    })),
  {
    files: ['web/app/**/*.ts', 'web/vocal-core/**/*.ts'],
    // Code Connect templates import the virtual `figma` module, so tsconfig.json leaves them out.
    ignores: ['web/app/**/*.figma.ts'],
    extends: [tseslint.configs.recommendedTypeChecked],
    languageOptions: {
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname },
    },
    rules: {
      '@typescript-eslint/no-unused-vars': ['error', { ignoreRestSiblings: true }],
      '@typescript-eslint/prefer-promise-reject-errors': ['error', { allowThrowingUnknown: true }],
      '@typescript-eslint/switch-exhaustiveness-check': 'error',
      'no-restricted-syntax': ['error', noDoubleCast, noParsedJsonCast],
    },
  },
  {
    files: ['tests/test_web/**/*.ts'],
    languageOptions: { parser: tseslint.parser },
    plugins: { '@typescript-eslint': tseslint.plugin },
    rules: {
      '@typescript-eslint/no-explicit-any': 'error',
      'no-restricted-syntax': ['error', noDoubleCast],
    },
  }
);
