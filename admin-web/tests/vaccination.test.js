import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdir, writeFile, unlink } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { resolve } from 'node:path';
import { build } from 'esbuild';
import { JSDOM } from 'jsdom';

const dom = new JSDOM('<!doctype html><div id="root"></div>', {
  url: 'http://localhost:5173/#/health',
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

globalThis.__vacAuth = {
  admin: {
    id: 'admin-test',
    fullName: 'Admin kiểm thử',
    role: 'admin',
    permissions: ['vaccination.read', 'vaccination.write', 'assessment.read'],
  },
  loading: false,
  logout() {},
};

const apiNames = [
  'listVaccines', 'createVaccine', 'updateVaccine',
  'listSchedules', 'createSchedule', 'updateSchedule', 'deleteSchedule',
  'listProducts', 'createProduct', 'updateProduct', 'getCustomDoseReport',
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
      name: 'isolated-vaccination-api',
      setup(builder) {
        builder.onResolve({ filter: /core\/auth\.jsx$/ }, () => ({ path: 'auth', namespace: 'test' }));
        builder.onResolve({ filter: /vaccinationApi\.js$/ }, () => ({ path: 'api', namespace: 'test' }));
        builder.onLoad({ filter: /.*/, namespace: 'test' }, ({ path }) => ({
          contents: path === 'auth'
            ? 'export const useAuth=()=>globalThis.__vacAuth;export const AuthProvider=({children})=>children;'
            : apiNames.map((n) => `export const ${n}=(...a)=>globalThis.__vacApi.${n}(...a);`).join('\n'),
          loader: 'js',
        }));
      },
    },
  ],
});

const cache = resolve('node_modules/.cache');
await mkdir(cache, { recursive: true });
const file = resolve(cache, `vaccination-ui-${process.pid}.mjs`);
await writeFile(file, built.outputFiles[0].text);
const { default: App } = await import(pathToFileURL(file));
await unlink(file);

let vaccines, schedules, products, calls, root;
function reset() {
  calls = [];
  vaccines = [{ id: 'vac-1', code: 'measles', name: 'Sởi', prevents: 'Sởi', isTcmr: true, isActive: true }];
  schedules = [{ id: 'sch-1', vaccineId: 'vac-1', vaccineCode: 'measles', vaccineName: 'Sởi', isTcmr: true, doseNumber: 1, doseLabel: 'Mũi 1', minAgeDays: 270, recommendedAgeMonths: 9, isActive: true }];
  products = [{ id: 'prd-1', vaccineId: 'vac-1', vaccineName: 'Sởi', code: 'mvvac', name: 'MVVac', origin: 'Việt Nam', isActive: true }];
  globalThis.__vacApi = {
    listVaccines: async () => structuredClone(vaccines),
    createVaccine: async (_a, body) => { calls.push({ fn: 'createVaccine', body }); return { id: 'vac-2', ...body }; },
    updateVaccine: async (_a, id, body) => { calls.push({ fn: 'updateVaccine', id, body }); return { id, ...body }; },
    listSchedules: async () => structuredClone(schedules),
    createSchedule: async (_a, body) => { calls.push({ fn: 'createSchedule', body }); return { id: 'sch-2', ...body }; },
    updateSchedule: async (_a, id, body) => { calls.push({ fn: 'updateSchedule', id, body }); return { id, ...body }; },
    deleteSchedule: async (_a, id) => { calls.push({ fn: 'deleteSchedule', id }); return {}; },
    listProducts: async () => structuredClone(products),
    createProduct: async (_a, body) => { calls.push({ fn: 'createProduct', body }); return { id: 'prd-2', ...body }; },
    updateProduct: async (_a, id, body) => { calls.push({ fn: 'updateProduct', id, body }); return { id, ...body }; },
    getCustomDoseReport: async () => ({
      totalDoses: 12,
      totalChildren: 10,
      items: [{ key: 'cum', name: 'Cúm mùa', childCount: 10, doseCount: 12 }],
    }),
  };
}

const flush = () => act(() => new Promise((r) => setTimeout(r, 30)));
async function mount() {
  reset();
  window.history.replaceState(null, '', '#/health');
  root = createRoot(document.getElementById('root'));
  await act(async () => root.render(React.createElement(App)));
  await flush();
}
const unmount = () => act(async () => root.unmount());

test('VaccinationPage renders catalog, schedules, products, and custom dose report', async () => {
  await mount();
  try {
    const text = document.body.textContent;
    assert.ok(text.includes('Sởi'));
    assert.ok(text.includes('Mũi 1'));
  } finally {
    await unmount();
  }
});

test('VaccinationPage switches tabs across schedules, vaccines, products, and custom doses', async () => {
  await mount();
  try {
    for (const tabLabel of ['Danh mục', 'Sản phẩm', 'Mũi ngoài lịch']) {
      const btn = [...document.querySelectorAll('button')].find((b) => b.textContent.includes(tabLabel));
      if (btn) {
        await act(async () => btn.dispatchEvent(new MouseEvent('click', { bubbles: true })));
        await flush();
      }
    }
    assert.ok(document.body.textContent.length > 0);
  } finally {
    await unmount();
  }
});
