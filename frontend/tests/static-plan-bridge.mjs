import { readFileSync } from 'node:fs';
import { buildStaticPlan } from '../src/lib/backend/staticPlan.ts';
const { models, capabilities } = JSON.parse(readFileSync(process.argv[2], 'utf8'));
console.log(JSON.stringify(models.map(model => buildStaticPlan(model, capabilities, model.load_cases[0].id))));
