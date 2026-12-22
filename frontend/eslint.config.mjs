import globals from "globals";
import pluginJs from "@eslint/js";
import tseslint from "typescript-eslint";
import pluginReactConfig from "eslint-plugin-react/configs/recommended.js";
import { fixupConfigRules } from "@eslint/compat";


export default [
  { ignores: ["dist/**"] },
  {languageOptions: { globals: {...globals.browser, ...globals.node} }},
  pluginJs.configs.recommended,
  ...tseslint.configs.recommended,
  { files: ["**/*.jsx"], languageOptions: { parserOptions: { ecmaFeatures: { jsx: true } } } },
  ...fixupConfigRules(pluginReactConfig),
  {
    // Fixtures are test and demo data; the app bundle must never import them, directly, lazily or via a story.
    files: ["client/**"],
    ignores: ["client/**/*.test.mts", "client/**/*.stories.tsx", "client/**/*.fixture.ts"],
    rules: {
      "no-restricted-imports": ["error", {
        patterns: [{
          group: ["**/*.fixture", "**/*.fixture.ts"],
          message: "Fixtures are test and demo data: import them only from tests, stories and browser specs.",
        }, {
          group: ["**/*.stories", "**/*.stories.tsx"],
          message: "Stories import fixtures: keep them out of app code.",
        }],
      }],
      "no-restricted-syntax": ["error", ...[
        "ImportExpression[source.value=/\\.(fixture|stories)(\\.tsx?)?$/]",
        "ImportExpression > TemplateLiteral[expressions.length=0] > TemplateElement[value.cooked=/\\.(fixture|stories)(\\.tsx?)?$/]",
      ].map(selector => ({
        selector,
        message: "Fixtures and stories are test and demo data: do not lazy-load them from app code.",
      }))],
    },
  },
  { files: ["webpack.config.js"], languageOptions: { sourceType: "commonjs" }, rules: { "@typescript-eslint/no-require-imports": "off", "@typescript-eslint/no-var-requires": "off" } },
];