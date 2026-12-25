"""CL-67 navigation helpers for browser gates.

The Research Workspace no longer has a separate Sample selector: the explorer tree is the one
navigator. These helpers only navigate (open tree nodes and disclosures); they assert nothing.
"""


def choose_sample(page, sample_id=None, name=None):
    """Click a sample in the explorer tree, opening its material/batch nodes first."""
    sel = f'button.mb-sample[data-sample-id="{sample_id}"]' if sample_id else None
    page.wait_for_function("""([sel,name])=>[...document.querySelectorAll('button.mb-sample')]
        .some(b=>sel?b.matches(sel):b.textContent.trim()===name)""", arg=[sel, name])
    page.evaluate("""([sel,name])=>{const b=[...document.querySelectorAll('button.mb-sample')]
        .find(b=>sel?b.matches(sel):b.textContent.trim()===name);
        for(let d=b.closest('details');d;d=d.parentElement.closest('details'))d.open=true;}""", [sel, name])
    button = page.locator(sel) if sel else page.locator("button.mb-sample", has_text=name).first
    button.click()


def open_explorer_details(page):
    """Open the collapsed details/formulation/history and batch-assignment sections in the explorer."""
    # Tree nodes and the CL-67 collapsible sections only; history disclosures keep their own state.
    page.evaluate("document.querySelectorAll('.mb-explorer details:not(.mb-history)').forEach(d=>d.open=true)")


def open_older_viewer(page, technique):
    """The FTIR and TGA file viewers are in no menu. The Workbook links to them, with or without data."""
    page.get_by_role("button", name="Quick Analysis", exact=True).click()
    page.locator(f'[data-technique="{technique.lower()}"] .studio-technique').click()
    page.get_by_role("button", name=f"Open the older {technique} viewer", exact=True).click()
    page.get_by_role("heading", level=1, name=f"Older {technique} viewer", exact=True).wait_for()
