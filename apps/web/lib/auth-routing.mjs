/** @typedef {"owner" | "cashier" | "customer"} UserRole */

const homeByRole = Object.freeze({
  owner: "/loyalty/owner",
  cashier: "/loyalty/cashier",
  customer: "/loyalty",
});

/** @param {UserRole} role */
export function homeForRole(role) {
  return homeByRole[role] ?? "/login";
}

const scopedCustomerPath = /^\/loyalty\/(merchant|program)\/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;

/** @param {string} path */
export function isCustomerPage(path) {
  return path === "/loyalty" || scopedCustomerPath.test(path);
}
