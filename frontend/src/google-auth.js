/**
 * Google OAuth helpers — replaces firebase.js
 * Uses @react-oauth/google (Google Identity Services) instead of Firebase.
 *
 * The ID token returned by Google is a standard RS256 JWT that the backend
 * verifies against Google's public keys. No Firebase dependency anywhere.
 */

export const GOOGLE_CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID;

/**
 * Store a fresh token and user info in localStorage.
 */
export const saveSession = (token, userInfo) => {
  localStorage.setItem('authToken', token);
  localStorage.setItem('user', JSON.stringify(userInfo));
};

/**
 * Clear session from localStorage.
 */
export const clearSession = () => {
  localStorage.removeItem('authToken');
  localStorage.removeItem('user');
};

/**
 * Read the stored token (used as a fallback when no fresh credential is at hand).
 */
export const getStoredToken = () => localStorage.getItem('authToken');

/**
 * Parse the base64url payload of a JWT without verifying it.
 * Only used on the frontend to extract display info (email, name, picture).
 * The backend always performs cryptographic verification.
 */
export const parseJwtPayload = (token) => {
  try {
    const base64Url = token.split('.')[1];
    const base64 = base64Url.replace(/-/g, '+').replace(/_/g, '/');
    const json = decodeURIComponent(
      atob(base64)
        .split('')
        .map((c) => '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2))
        .join('')
    );
    return JSON.parse(json);
  } catch {
    return null;
  }
};

/**
 * Build a user object from a Google ID token credential string.
 */
export const buildUserFromCredential = (credential) => {
  const payload = parseJwtPayload(credential);
  if (!payload) return null;
  return {
    uid: payload.sub,
    email: payload.email,
    displayName: payload.name,
    photoURL: payload.picture,
    token: credential,
  };
};
