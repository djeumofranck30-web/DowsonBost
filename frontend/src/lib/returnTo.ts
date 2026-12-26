const KEY = "dowsonbost.return-to";

/** Page to open again after signing in or signing up. In this tab only: Google sends the browser back to it. */
export const returnLater = (path: string) => sessionStorage.setItem(KEY, path);

/** Where to go once signed in; the home page when nothing was asked. */
export const returnPath = () => sessionStorage.getItem(KEY) ?? "/";

/** The page asked for is open: the next sign-in starts from the home page. */
export const forgetReturn = () => sessionStorage.removeItem(KEY);
