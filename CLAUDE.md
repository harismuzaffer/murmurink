# Murmurink: speak Arabic, English or Urdu, see it written in your own handwriting

## Goals (every decision is judged against these)
1. **Speed:** words appear while the user is still speaking. This is a hard requirement from the user:
   a design that waits for the user to stop before showing text is rejected, however accurate it is.
   Input is speech in Arabic, English or Urdu, output is text in that language. Targets on this laptop, CPU only:
   each word visible 200-300 ms after it is spoken (user's target; 500 ms is the worst acceptable 95th percentile);
   final text under 700 ms after speech ends;
   handwriting render under 50 ms per update.
2. **Likeness:** output looks as close as possible to the user's own handwriting, taken from a photo or scan of a page.
3. **Free and local:** no paid services, no network calls at runtime. Model downloads happen once, at setup.

## Machine
AMD Ryzen 7 PRO 4750U (8 cores, 16 threads), 22 GB RAM (about 13 GB free), no CUDA GPU, Fedora.
Python through `uv` (3.12 is installed), Node 22.

## Code rules
- Plain, readable code. Short functions, obvious names, no clever one-liners.
- Inline comments explain *why*. Public functions and modules get a brief docstring.
- Handle errors properly; never silence them. Validate user input and uploads.
- Every new dependency is listed in `docs/DEPENDENCIES.md` with its reason and licence.
- Never report a result that was not measured. Say "not tested" instead.
- Do not commit or push. Do not install system packages.

## Tickets
`docs/BOARD.md` lists every ticket and its status. Only the orchestrator edits the board.
Each worker writes its log in `docs/tickets/<ID>.md`: what was done, evidence, what is left.
Workers edit only the folders their ticket names.
