import { describe, test } from 'node:test';
import assert from 'node:assert/strict';
import eslint from 'eslint';

type LintResult = { messages: { ruleId: string | null; message: string }[] };
type FlatESLint = { lintText(code: string, options: { filePath: string }): Promise<LintResult[]> };
// @types/eslint does not declare loadESLint (ESLint 8.57); it returns the flat-config linter that `yarn lint` uses.
const { loadESLint } = eslint as unknown as { loadESLint(options: { useFlatConfig: boolean }): Promise<new () => FlatESLint> };

const guardRules = new Set(['no-restricted-imports', 'no-restricted-syntax']);

async function restrictedImports(filePath: string, code: string): Promise<number> {
    const Linter = await loadESLint({ useFlatConfig: true });
    const [result] = await new Linter().lintText(code, { filePath });
    // Parse errors and ignored-file warnings carry no rule id; fail on them so a skipped lint cannot pass as allowed.
    assert.deepEqual(result.messages.filter(message => message.ruleId === null).map(message => message.message), []);
    return result.messages.filter(message => message.ruleId !== null && guardRules.has(message.ruleId)).length;
}

describe('fixture imports', () => {
    test('app code cannot import a fixture', async () => {
        assert.equal(await restrictedImports('client/pages/parent/Example.tsx', "import { demoLockerMap } from '../../api/lockerMap.fixture';\n"), 1);
        assert.equal(await restrictedImports('client/api/example.ts', "import { demoLockerMap } from './lockerMap.fixture.ts';\n"), 1);
    });

    test('app code cannot lazy-load a fixture', async () => {
        assert.equal(await restrictedImports('client/pages/parent/Example.tsx', "export const load = () => import('../../api/lockerMap.fixture');\n"), 1);
        assert.equal(await restrictedImports('client/pages/parent/Example.tsx', "export const load = () => import(`../../api/lockerMap.fixture`);\n"), 1);
    });

    test('app code cannot reach a fixture through a story', async () => {
        assert.equal(await restrictedImports('client/pages/parent/Example.tsx', "import * as stories from './LockerPickerPage.stories';\n"), 1);
        assert.equal(await restrictedImports('client/pages/parent/Example.tsx', "export const load = () => import('./LockerPickerPage.stories.tsx');\n"), 1);
    });

    test('tests and stories may import a fixture', async () => {
        assert.equal(await restrictedImports('client/api/example.test.mts', "import { demoLockerMap } from './lockerMap.fixture.ts';\n"), 0);
        assert.equal(await restrictedImports('client/pages/parent/Example.stories.tsx', "import { demoLockerMap } from '../../api/lockerMap.fixture';\n"), 0);
    });
});
