// Run through Playwright CLI from a disposable workspace containing the pinned IFC.
async (page) => {
  const name = `Browser IFC acceptance ${Date.now()}`;
  await page.getByLabel("Project name", { exact: true }).fill(name);
  await page.getByLabel("Synthetic project", { exact: true }).check();
  await page.getByRole("button", { name: "Create project" }).click();
  await page.getByRole("heading", { name, exact: true }).waitFor();
  await page.getByLabel("File", { exact: true }).setInputFiles("Building-Architecture.ifc");
  await page.getByRole("button", { name: "Upload", exact: true }).click();
  await page.getByText(/IFC4 · 15 entities/).waitFor({ timeout: 55_000 });
  await page.getByRole("button", { name: "Import 1 selected sources" }).click();
  const twin = page.getByRole("link", { name: "Open twin, timeline and evidence" }).first();
  await twin.waitFor({ timeout: 45_000 });
  await page.screenshot({ path: "onboarding.png", fullPage: true });
  await twin.click();
  await page.getByText(name, { exact: false }).first().waitFor({ timeout: 20_000 });
  await page.getByText("v1", { exact: true }).first().waitFor();
  return page.url();
}
