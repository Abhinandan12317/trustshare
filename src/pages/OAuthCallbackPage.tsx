import {useEffect, useState} from 'react';
import {Link, useNavigate} from 'react-router-dom';
import {ShieldCheck} from 'lucide-react';
import {useAuth} from '../context/AuthContext';

export function OAuthCallbackPage() {
  const {completeOAuthLogin} = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const hash = window.location.hash.replace(/^#/, '');
    const params = new URLSearchParams(hash);
    const errParam = params.get('error');
    const token = params.get('access_token');

    if (errParam) {
      setError(`OAuth2 sign-in failed (${errParam.replace(/_/g, ' ')}).`);
      return;
    }
    if (!token) {
      setError('No authentication token received from OAuth2 provider.');
      return;
    }

    completeOAuthLogin(token)
      .then(() => {
        window.history.replaceState(null, '', '/dashboard');
        navigate('/dashboard', {replace: true});
      })
      .catch(() => {
        setError('Could not complete OAuth2 sign-in. Please try again.');
      });
  }, [completeOAuthLogin, navigate]);

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center p-6">
      <div className="bg-white border border-slate-200 rounded-lg p-8 max-w-sm w-full text-center">
        <div className="h-10 w-10 mx-auto rounded-md bg-slate-900 text-white flex items-center justify-center mb-4">
          <ShieldCheck className="h-5 w-5" />
        </div>
        {error ? (
          <>
            <h1 className="text-base font-semibold text-slate-900">Sign-in Error</h1>
            <p className="text-xs text-red-700 mt-2">{error}</p>
            <Link
              to="/login"
              className="mt-5 inline-block px-4 py-2 text-xs font-medium text-white bg-slate-900 rounded-md"
            >
              Return to Sign In
            </Link>
          </>
        ) : (
          <>
            <h1 className="text-base font-semibold text-slate-900">Completing sign-in...</h1>
            <p className="text-xs text-slate-500 mt-1">Verifying your SSO session.</p>
          </>
        )}
      </div>
    </div>
  );
}
