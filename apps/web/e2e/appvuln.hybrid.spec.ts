/**
 * Matriz APPVULN: percorre todos os casos do wizard (catálogo → review → análise).
 * Variáveis: APPVULN_UI_MATRIX (JSON com cases), APPVULN_RESULTS_ROOT (pasta de saída).
 */
import fs from "node:fs";
import path from "node:path";
import { expect, test, type Dialog } from "@playwright/test";

type MatrixCase = {
  lab_id: string;
  template_id: string;
  case_key: string;
};

type CaseResult = {
  case_key: string;
  lab_id: string;
  template_id: string;
  ok: boolean;
  error?: string;
  screenshot?: string;
};

/**
 * Coerces a value read from the matrix JSON to text. Only primitives have a useful
 * string form: `String()` on an object or array yields "[object Object]", which would
 * quietly become a lab id, template id or case key and then a screenshot filename.
 * Non-primitives take the fallback instead.
 */
function asText(value: unknown, fallback = ""): string {
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return fallback;
}

function loadCases(): MatrixCase[] {
  const matrixPath = process.env.APPVULN_UI_MATRIX;
  if (!matrixPath || !fs.existsSync(matrixPath)) {
    throw new Error(`APPVULN_UI_MATRIX missing or not found: ${matrixPath ?? "<unset>"}`);
  }
  const payload = JSON.parse(fs.readFileSync(matrixPath, "utf-8")) as { cases: Array<Record<string, unknown>> };
  return payload.cases.map((item) => {
    const lab = asText(item.lab_id);
    const dir = asText(item.case_dir_name);
    const tpl = asText(item.template_id);
    const fallbackKey = dir ? `${lab}/${dir}` : `${lab}/${tpl}`;
    return {
      lab_id: lab,
      template_id: tpl,
      case_key: asText(item.case_key, fallbackKey),
    };
  });
}

function resultsPaths() {
  const resultsRoot = process.env.APPVULN_RESULTS_ROOT;
  if (!resultsRoot) {
    throw new Error("APPVULN_RESULTS_ROOT is required.");
  }
  const runDir = path.join(resultsRoot, "00-controle-geral", "04-log-de-execucao");
  const screenshotDir = path.join(runDir, "auto-ui-screenshots");
  fs.mkdirSync(screenshotDir, { recursive: true });
  return {
    runDir,
    screenshotDir,
    summaryPath: path.join(runDir, "auto-playwright-summary.json"),
  };
}

test("catalog -> wizard -> review works for all template cases", async ({ page }) => {
  // External "App-vuln" lab suite: only runs when its dataset env vars are provided
  // (driven by its own harness). Without them, skip cleanly instead of failing the run.
  test.skip(
    !process.env.APPVULN_UI_MATRIX || !process.env.APPVULN_RESULTS_ROOT,
    "APPVULN_UI_MATRIX/APPVULN_RESULTS_ROOT not set — external App-vuln dataset suite.",
  );
  test.setTimeout(20 * 60 * 1000);
  const cases = loadCases();
  const paths = resultsPaths();
  const results: CaseResult[] = [];
  const failures: CaseResult[] = [];

  for (const item of cases) {
    const screenshotName = `auto-ui-${item.lab_id}-${item.template_id}.png`;
    const screenshotPath = path.join(paths.screenshotDir, screenshotName);
    try {
      await page.goto("/templates");
      const filtered = page.waitForResponse((response) => {
        const url = new URL(response.url());
        return url.pathname.endsWith("/v1/templates") && url.searchParams.get("q") === item.template_id;
      });
      await page.locator("#tpl-search").fill(item.template_id);
      expect((await filtered).ok()).toBe(true);
      const row = page.getByTestId(`tpl-row-${item.template_id}`);
      await expect(row).toBeVisible({ timeout: 30000 });
      await row.getByRole("button").click();
      const useBtn = page.getByRole("button", {
        name: /Usar este template|Use this template|Use template/i,
      });
      await expect(useBtn).toBeEnabled({ timeout: 60000 });
      const acceptReplacement = (dialog: Dialog) => dialog.accept();
      page.once("dialog", acceptReplacement);
      try {
        const instantiated = page.waitForResponse((response) =>
          new URL(response.url()).pathname.endsWith(`/v1/templates/${item.template_id}/instantiate`),
        );
        await useBtn.click();
        expect((await instantiated).status()).toBe(201);
      } finally {
        page.off("dialog", acceptReplacement);
      }

      await expect(page).toHaveURL(/\/wizard$/);
      await expect(page.getByLabel(/Título do modelo|Model title/i)).toBeVisible({ timeout: 15000 });

      await page.goto("/review");
      await expect(page.getByRole("button", { name: /Validar modelo|Validate on server/i })).toBeVisible({
        timeout: 15000,
      });
      await page.getByRole("button", { name: /Validar modelo|Validate on server/i }).click();
      await expect(page.getByText(/schema/i)).toBeVisible({ timeout: 15000 });

      await page.getByRole("link", { name: /Analisar modelo|Run analysis/i }).click();
      await expect(page).toHaveURL(/\/analysis$/);
      await expect(page.getByRole("button", { name: /Recomendar metodologia|Recommend methodology/i })).toBeVisible({
        timeout: 15000,
      });

      const recommendation = page.waitForResponse((response) =>
        new URL(response.url()).pathname.endsWith("/v1/models/recommend-methodology"),
      );
      await page.getByRole("button", { name: /Recomendar metodologia|Recommend methodology/i }).click();
      const response = await recommendation;
      expect(response.ok()).toBe(true);
      const recommended: { methodology: string } = await response.json();
      await expect(page.locator("#methodology")).toHaveValue(recommended.methodology);
      const analysis = page.waitForResponse((response) =>
        new URL(response.url()).pathname.endsWith("/v1/models/analyze"),
      );
      await page.getByRole("button", { name: /Gerar análise|Generate analysis/i }).click();
      expect((await analysis).ok()).toBe(true);

      await page.screenshot({ path: screenshotPath, fullPage: true });
      results.push({
        case_key: item.case_key,
        lab_id: item.lab_id,
        template_id: item.template_id,
        ok: true,
        screenshot: screenshotPath,
      });
    } catch (error) {
      await page.screenshot({ path: screenshotPath, fullPage: true }).catch(() => undefined);
      const result: CaseResult = {
        case_key: item.case_key,
        lab_id: item.lab_id,
        template_id: item.template_id,
        ok: false,
        error: error instanceof Error ? error.message : String(error),
        screenshot: screenshotPath,
      };
      results.push(result);
      failures.push(result);
    }
  }

  const summary = {
    generated_at: new Date().toISOString(),
    total_cases: cases.length,
    ok_cases: results.filter((item) => item.ok).length,
    failed_cases: failures.length,
    results,
  };
  fs.writeFileSync(paths.summaryPath, JSON.stringify(summary, null, 2), "utf-8");

  expect(failures, JSON.stringify(failures, null, 2)).toEqual([]);
});
