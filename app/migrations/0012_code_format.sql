-- New arrangement code: flower-style-{spikes x3}{seq:03d}, e.g. 243-TT-6001. Existing codes are untouched (immutable).
UPDATE collection SET code_template = '{flower}-{style}-{qty}{seq:03d}' WHERE code = 'lan';
