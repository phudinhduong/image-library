-- Sendable photos at the size customers see best: most originals (Zalo, phones) are 2560 px on the long edge.
-- The redraw job at the next server start (rerender.DRAWING) redraws the old 1600 px pictures from their originals.
UPDATE collection SET long_edge_px = 2560, jpeg_quality = 90 WHERE long_edge_px = 1600;
