/**
 * Manual modelling (features, sketches, assemblies by buttons and dialogs) is built but not offered by default: it needs a
 * plan of its own before it is a release.  While this is false the editor has the code mode only: no mode switch, no
 * command bar, none of its keys, and the notebook is where a model is made.  Nothing of manual mode is removed.
 *
 * `VITE_MANUAL_MODE=1 npm run dev` (or a build made with it) turns it on, to work on it without changing the release.
 */
export const MANUAL_MODE = import.meta.env.VITE_MANUAL_MODE === "1";
