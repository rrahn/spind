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
    // Fixtures are test and demo data; the app bundle must never import them.
    files: ["client/**"],
    ignores: ["client/**/*.test.mts", "client/**/*.stories.tsx", "client/**/*.fixture.ts"],
    rules: {
      "no-restricted-imports": ["error", {
        patterns: [{
          group: ["**/*.fixture", "**/*.fixture.ts"],
          message: "Fixtures are test and demo data: import them only from tests, stories and browser specs.",
        }],
      }],
    },
  },
  { files: ["webpack.config.js"], languageOptions: { sourceType: "commonjs" }, rules: { "@typescript-eslint/no-require-imports": "off", "@typescript-eslint/no-var-requires": "off" } },
];