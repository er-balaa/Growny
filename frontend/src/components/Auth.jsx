import React, { useState } from 'react';
import { useGoogleLogin } from '@react-oauth/google';
import { buildUserFromCredential, saveSession } from '../google-auth.js';
import './Auth.css';

const Auth = ({ user, onAuthStateChange }) => {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const login = useGoogleLogin({
    // Request an ID token (credential) rather than an access token
    flow: 'implicit',
    onSuccess: async (tokenResponse) => {
      try {
        // tokenResponse.access_token — use it to fetch profile from Google
        // We'll fetch user info from Google's userinfo endpoint to get sub/email/name/picture
        const res = await fetch('https://www.googleapis.com/oauth2/v3/userinfo', {
          headers: { Authorization: `Bearer ${tokenResponse.access_token}` },
        });
        if (!res.ok) throw new Error('Failed to fetch user info from Google');
        const profile = await res.json();

        const userInfo = {
          uid: profile.sub,
          email: profile.email,
          displayName: profile.name,
          photoURL: profile.picture,
          token: tokenResponse.access_token,
        };

        saveSession(tokenResponse.access_token, userInfo);
        onAuthStateChange(userInfo);
      } catch (err) {
        console.error('Google login error:', err);
        setError('Failed to complete sign-in. Please try again.');
      } finally {
        setLoading(false);
      }
    },
    onError: (err) => {
      console.error('Google OAuth error:', err);
      setError('Sign-in failed. Please try again.');
      setLoading(false);
    },
    onNonOAuthError: (err) => {
      if (err.type === 'popup_closed') {
        // User closed the popup — not an error worth showing
      } else {
        setError('Pop-up was blocked. Please allow pop-ups and try again.');
      }
      setLoading(false);
    },
  });

  const handleGoogleSignIn = () => {
    setLoading(true);
    setError(null);
    login();
  };

  const handleSignOut = () => {
    onAuthStateChange(null);
  };

  if (user) {
    return (
      <button onClick={handleSignOut} className="btn-secondary">
        Sign Out
      </button>
    );
  }

  return (
    <div className="auth-login-section">
      {error && (
        <div className="auth-error">
          <span className="error-icon">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path>
              <line x1="12" y1="9" x2="12" y2="13"></line>
              <line x1="12" y1="17" x2="12.01" y2="17"></line>
            </svg>
          </span>
          <span>{error}</span>
        </div>
      )}

      <button
        onClick={handleGoogleSignIn}
        disabled={loading}
        className="google-auth-btn"
        id="google-signin-btn"
      >
        {loading ? (
          <span style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <svg className="loading-spinner" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
              <circle cx="12" cy="12" r="10" strokeDasharray="60" strokeDashoffset="20" />
            </svg>
            Signing in...
          </span>
        ) : (
          <>
            <svg className="google-icon" viewBox="0 0 24 24">
              <path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.1z" fill="#4285F4"/>
              <path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853"/>
              <path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" fill="#FBBC05"/>
              <path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" fill="#EA4335"/>
            </svg>
            Sign in with Google
          </>
        )}
      </button>

      <p className="auth-privacy-note">
        Your data is securely stored and encrypted
      </p>
    </div>
  );
};

export default Auth;
