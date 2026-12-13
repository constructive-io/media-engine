import { coreDefinitions, evaluate, NodeDefinitionWithImpl, uiDefinitions } from '@fbp/evaluator';

/**
 * An escalation graph's shape, with the engine nodes stubbed: a cheap check decides, and the expensive
 * step on the other arm is never run (the evaluator pulls a node only when its output is demanded).
 */
const calls: string[] = [];
const stub = (name: string, outputs: string[], impl: (i: any) => any): NodeDefinitionWithImpl => ({
  context: 'js', category: 'watch', name, inputs: [{ name: 'in', type: 'any' }, { name: 'when', type: 'any', optional: name === 'cheap' }],
  outputs: outputs.map(o => ({ name: o, type: 'any' })), impl: (i: any) => { calls.push(name); return impl(i); }
});
const defs = [
  ...coreDefinitions, ...uiDefinitions,
  stub('cheap', ['facts'], i => ({ facts: { worth: i.in.worth } })),
  stub('expensive', ['result'], () => ({ result: { verdict: 'escalate', next: 'incident' } })),
  stub('done', ['result'], () => ({ result: { verdict: 'done' } }))
];
const graph: any = {
  name: 'lazy', context: 'js',
  nodes: [
    { name: 'item', type: 'core:graphInput', props: [{ name: 'portName', type: 'string', value: 'item' }] },
    { name: 'cheap', type: 'watch:cheap' },
    { name: 'worth', type: 'json:select', props: [{ name: 'path', type: 'string', value: 'worth' }] },
    { name: 'branch', type: 'flow:branch', props: [{ name: 'operator', type: 'string', value: 'truthy' }] },
    { name: 'expensive', type: 'watch:expensive' },
    { name: 'done', type: 'watch:done' },
    { name: 'merge', type: 'flow:merge' },
    { name: 'result', type: 'core:graphOutput', props: [{ name: 'portName', type: 'string', value: 'result' }] }
  ],
  edges: [
    ['item.value', 'cheap.in'], ['cheap.facts', 'worth.obj'], ['worth.value', 'branch.value'],
    ['branch.true', 'expensive.when'], ['item.value', 'expensive.in'], ['branch.false', 'done.when'], ['item.value', 'done.in'],
    ['expensive.result', 'merge.a'], ['done.result', 'merge.b'], ['merge.value', 'result.value']
  ].map(([a, b]) => ({ src: { node: a.split('.')[0], port: a.split('.')[1] }, dst: { node: b.split('.')[0], port: b.split('.')[1] } }))
};
const run = (item: any) => evaluate(graph, { definitions: defs, outputNode: 'result', outputPort: 'value', inputs: { item } });

describe('escalation graphs are lazy', () => {
  beforeEach(() => { calls.length = 0; });
  it('never runs the expensive step when the cheap check says no', async () => {
    expect((await run({ worth: false })).verdict).toBe('done');
    expect(calls).toEqual(['cheap', 'done']);
  });
  it('runs it, and hands on to the next graph, when the cheap check says yes', async () => {
    expect(await run({ worth: true })).toEqual({ verdict: 'escalate', next: 'incident' });
    expect(calls).toEqual(['cheap', 'expensive']);
  });
});
