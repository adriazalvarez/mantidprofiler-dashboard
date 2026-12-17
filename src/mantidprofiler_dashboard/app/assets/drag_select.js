/*
 * Click and drag across rows of the runs table, or of the compare page's Scripts table, to select them.
 *
 * AG Grid has no drag-to-select for rows, so this adds one. While dragging, the rows under the drag
 * are highlighted (class "row-drag-preview"); the selection is applied once, on mouse up, so the
 * figure is redrawn once rather than for every row passed over.
 * A plain drag replaces the selection; holding ctrl (cmd on macOS) when it starts adds to it.
 * Single clicks are left to AG Grid (rowSelection.enableClickSelection in layout.py).
 */
(function () {
  const GRID_IDS = ["runs-grid", "compare-scripts-grid"];

  function enableDragSelect(api, gridId) {
    let anchor = null; // displayed row index where the drag started
    let current = null; // displayed row index under the mouse
    let dragging = false; // true once the mouse has moved to another row
    let additive = false;

    const range = () => [Math.min(anchor, current), Math.max(anchor, current)];

    function paintPreview() {
      const [lo, hi] = dragging ? range() : [1, 0];
      document.querySelectorAll(`#${gridId} .ag-row[row-index]`).forEach((row) => {
        const index = Number(row.getAttribute("row-index"));
        row.classList.toggle("row-drag-preview", index >= lo && index <= hi);
      });
    }

    function finish() {
      if (anchor === null) return;
      if (dragging) {
        const [lo, hi] = range();
        const nodes = [];
        for (let i = lo; i <= hi; i++) {
          const node = api.getDisplayedRowAtIndex(i);
          if (node && node.selectable) nodes.push(node);  // isRowSelectable: rows without a profile
        }
        if (!additive) api.deselectAll();
        api.setNodesSelected({ nodes, newValue: true });
      }
      dragging = false;
      anchor = current = null;
      paintPreview();
    }

    api.addEventListener("cellMouseDown", (e) => {
      if (e.event.button !== 0 || e.rowIndex == null) return;
      anchor = current = e.rowIndex;
      dragging = false;
      additive = e.event.ctrlKey || e.event.metaKey;
    });

    api.addEventListener("cellMouseOver", (e) => {
      if (anchor === null || e.rowIndex == null || e.rowIndex === current) return;
      if (!(e.event.buttons & 1)) return finish(); // the button was released outside the page
      current = e.rowIndex;
      dragging = true;
      paintPreview();
    });

    document.addEventListener("mouseup", finish);
  }

  function whenReady() {
    if (window.dash_ag_grid && window.dash_ag_grid.getApiAsync) {
      GRID_IDS.forEach((id) => window.dash_ag_grid.getApiAsync(id).then((api) => enableDragSelect(api, id)));
    } else {
      setTimeout(whenReady, 100);
    }
  }
  whenReady();
})();
