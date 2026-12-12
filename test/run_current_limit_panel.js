const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const sources = process.argv.length > 2 ? process.argv.slice(2) :
    fs.readdirSync(root).filter(name => /^TopbandV2_07_.*\.ino$/.test(name))
        .map(name => path.join(root, name));

const green = '#10b981';
const amber = '#f59e0b';
const cases = [
    ['unrestricted', {cfg_chg: 60, cfg_dis: 60, max_chg: 60, max_dis: 60},
        [green, 60, 60], [green, 60, 60]],
    ['restricted charge', {cfg_chg: 60, cfg_dis: 40, max_chg: 30, max_dis: 40},
        [amber, 30, 60], [green, 40, 40]],
    ['blocked discharge', {cfg_chg: 60, cfg_dis: 40, max_chg: 60, max_dis: 0},
        [green, 60, 60], [amber, 0, 40]],
    ['missing baselines', {max_chg: 0, max_dis: 0},
        [green, 0, 0], [green, 0, 0]],
];

function readLimit(element) {
    const match = element.innerHTML.match(/color:(#[\da-f]+)">(\d+) A<.*>\/ (\d+) A</);
    assert.ok(match, `Unexpected current-limit markup: ${element.innerHTML}`);
    return [match[1], Number(match[2]), Number(match[3])];
}

for (const source of sources) {
    const sketch = fs.readFileSync(source, 'utf8');
    const block = sketch.match(/\/\/ --- Live display \(runtime vs configured limits\) ---\n([\s\S]*?)^ {8}\}/m);
    assert.ok(block, `${source}: missing live current-limit block`);
    const render = new Function('d', 'document', block[1] + '}');
    for (const [name, victron, charge, discharge] of cases) {
        const elements = {v_chg: {}, v_dis: {}};
        render({victron, config: {cnt: 2, chg: 30, dis: victron.cfg_dis === 40 ? 20 : 30}},
            {getElementById: id => elements[id]});
        const actual = [readLimit(elements.v_chg), readLimit(elements.v_dis)];
        const expected = [charge, discharge];
        try {
            assert.deepEqual(actual, expected);
        } catch (error) {
            if (!(error instanceof assert.AssertionError)) throw error;
            console.error(`FAIL ${path.basename(source)}: ${name}: got ${JSON.stringify(actual)}, expected ${JSON.stringify(expected)}`);
            process.exitCode = 1;
        }
    }
    if (!process.exitCode) console.log(`PASS ${path.basename(source)}: current-limit baselines and colors`);
}
