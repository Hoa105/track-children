import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdir, writeFile, unlink } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { resolve } from 'node:path';
import { build } from 'esbuild';
import { JSDOM } from 'jsdom';

const dom = new JSDOM('<!doctype html><div id="root"></div>', {
  url: 'http://localhost:5173/#/activities',
  pretendToBeVisual: true,
});
Object.assign(globalThis, {
  window: dom.window,
  document: dom.window.document,
  HTMLElement: dom.window.HTMLElement,
  Event: dom.window.Event,
  MouseEvent: dom.window.MouseEvent,
  IS_REACT_ACT_ENVIRONMENT: true,
});
Object.defineProperty(globalThis, 'navigator', { value: dom.window.navigator, configurable: true });
window.confirm = () => true;

const React = await import('react');
const { act } = React;
const { createRoot } = await import('react-dom/client');

globalThis.__actAuth = {
  admin: {
    id: 'admin-test',
    fullName: 'Admin kiểm thử',
    role: 'admin',
    permissions: ['activity.read', 'activity.write', 'assessment.read'],
  },
  loading: false,
  logout() {},
};

const apiNames = [
  'listGroups', 'createGroup', 'updateGroup',
  'listActivities', 'getActivity', 'createActivity', 'updateActivity',
  'saveSteps', 'uploadImage', 'updateMedia', 'deleteMedia',
];

const built = await build({
  entryPoints: [resolve('src/app/App.jsx')],
  bundle: true,
  platform: 'node',
  format: 'esm',
  write: false,
  external: ['react', 'react-dom', 'react-dom/client'],
  plugins: [
    {
      name: 'isolated-activities-api',
      setup(builder) {
        builder.onResolve({ filter: /core\/auth\.jsx$/ }, () => ({ path: 'auth', namespace: 'test' }));
        builder.onResolve({ filter: /activitiesApi\.js$/ }, () => ({ path: 'api', namespace: 'test' }));
        builder.onLoad({ filter: /.*/, namespace: 'test' }, ({ path }) => ({
          contents: path === 'auth'
            ? 'export const useAuth=()=>globalThis.__actAuth;export const AuthProvider=({children})=>children;'
            : `${apiNames.map((n) => `export const ${n}=(...a)=>globalThis.__actApi.${n}(...a);`).join('\n')}
               export const STATUS={draft:{label:"Nháp",tone:"orange"},published:{label:"Đã xuất bản",tone:"green"},hidden:{label:"Đã ẩn",tone:"gray"}};
               export const KDST_ITEMS=[["A01","Đi lên cầu thang"]];`,
          loader: 'js',
        }));
      },
    },
  ],
});

const cache = resolve('node_modules/.cache');
await mkdir(cache, { recursive: true });
const file = resolve(cache, `activities-ui-${process.pid}.mjs`);
await writeFile(file, built.outputFiles[0].text);
const { default: App } = await import(pathToFileURL(file));
await unlink(file);

let groups, activities, calls, root;
function reset() {
  calls = [];
  groups = [{ id: 'grp-1', name: 'Vận động thô', slug: 'gross-motor', sortOrder: 1, isActive: true }];
  activities = [{
    id: 'act-1',
    groupId: 'grp-1',
    groupName: 'Vận động thô',
    title: 'Tập đứng vịn',
    name: 'Tập đứng vịn',
    slug: 'tap-dung-vin',
    ageFromMonths: 9,
    ageToMonths: 12,
    durationMinutes: 10,
    status: 'draft',
    summary: 'Hỗ trợ bé đứng vịn',
    materialItems: ['Ghế vững'],
    needsAdult: true,
    content: {},
    steps: [{ orderIndex: 1, title: 'Bước 1', instruction: 'Đặt tay bé lên ghế vững.' }],
    media: [],
  }];
  globalThis.__actApi = {
    listGroups: async () => structuredClone(groups),
    createGroup: async (_a, body) => { calls.push({ fn: 'createGroup', body }); return { id: 'grp-2', ...body }; },
    updateGroup: async (_a, id, body) => { calls.push({ fn: 'updateGroup', id, body }); return { id, ...body }; },
    listActivities: async () => structuredClone(activities),
    getActivity: async (_a, id) => structuredClone(activities.find((x) => x.id === id)),
    createActivity: async (_a, body) => {
      calls.push({ fn: 'createActivity', body });
      const created = { id: 'act-2', ...body, status: 'draft', steps: [], media: [] };
      activities.push(created);
      return structuredClone(created);
    },
    updateActivity: async (_a, id, body) => {
      calls.push({ fn: 'updateActivity', id, body });
      const row = activities.find((x) => x.id === id);
      Object.assign(row, body);
      return structuredClone(row);
    },
    saveSteps: async (_a, id, steps) => {
      calls.push({ fn: 'saveSteps', id, steps });
      const row = activities.find((x) => x.id === id);
      row.steps = structuredClone(steps);
      return structuredClone(row);
    },
    uploadImage: async () => ({}),
    updateMedia: async () => ({}),
    deleteMedia: async () => ({}),
  };
}

const flush = () => act(() => new Promise((r) => setTimeout(r, 30)));
async function mount(path = '/activities') {
  reset();
  window.history.replaceState(null, '', `#${path}`);
  root = createRoot(document.getElementById('root'));
  await act(async () => root.render(React.createElement(App)));
  await flush();
}
const unmount = () => act(async () => root.unmount());

test('ActivitiesPage lists activities and supports publish/hide toggle', async () => {
  await mount('/activities');
  try {
    assert.ok(document.body.textContent.includes('Tập đứng vịn'));
    assert.ok(document.body.textContent.includes('Vận động thô'));
    const publishBtn = [...document.querySelectorAll('button')].find((b) => b.textContent.includes('Xuất bản'));
    assert.ok(publishBtn, 'Expected Xuất bản button');
    await act(async () => publishBtn.dispatchEvent(new MouseEvent('click', { bubbles: true })));
    await flush();
    assert.equal(calls.at(-1).fn, 'updateActivity');
    assert.equal(calls.at(-1).body.status, 'published');
  } finally {
    await unmount();
  }
});

test('ActivityDetailPage renders instructional steps and saves updated steps', async () => {
  await mount('/activities/act-1');
  try {
    const values = [...document.querySelectorAll('input,textarea')].map((el) => el.value);
    assert.ok(values.some((v) => v.includes('Tập đứng vịn')), `Expected title in inputs, got ${values.join('|')}`);
    assert.ok(values.some((v) => v.includes('Đặt tay bé lên ghế vững.')), 'Expected step instruction in textarea');
    const addStepBtn = [...document.querySelectorAll('button')].find((b) => b.textContent.includes('Thêm bước'));
    assert.ok(addStepBtn, 'Expected Thêm bước button');
    await act(async () => addStepBtn.dispatchEvent(new MouseEvent('click', { bubbles: true })));
    await flush();
    const saveStepsBtn = [...document.querySelectorAll('button')].find((b) => b.textContent.includes('Lưu các bước'));
    assert.ok(saveStepsBtn && !saveStepsBtn.disabled, 'Expected enabled Lưu các bước button');
    await act(async () => saveStepsBtn.dispatchEvent(new MouseEvent('click', { bubbles: true })));
    await flush();
    assert.equal(calls.at(-1).fn, 'saveSteps');
    assert.equal(calls.at(-1).id, 'act-1');
  } finally {
    await unmount();
  }
});
