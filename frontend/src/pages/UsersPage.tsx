import React, { useState } from 'react';
import { UserPlus } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { invalidateQueryCache, useQueryResource } from '../hooks/useQueryResource';
import { Badge, Button, Card, ErrorBanner, LoadingSpinner, SuccessBanner } from '../components/UI';

interface UserRow {
  id: number;
  full_name: string;
  email: string;
  role: string;
  is_active: boolean;
}

/** User administration: create/list accounts (System Administrator). */
export const UsersPage: React.FC = () => {
  const [showForm, setShowForm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [queryErrorDismissed, setQueryErrorDismissed] = useState(false);

  const [form, setForm] = useState({
    full_name: '',
    email: '',
    password: '',
    role: 'Facility Manager',
    facility_id: '',
  });

  const usersQuery = useQueryResource<UserRow[]>(
    ['users'],
    async (signal) => (await api.get('/api/users', { signal })).data,
  );
  const users = usersQuery.data ?? [];

  const minPasswordLength = form.role === 'System Administrator' ? 12 : 8;

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    if (form.password.length < minPasswordLength) {
      setError(`Password must be at least ${minPasswordLength} characters.`);
      return;
    }
    try {
      await api.post('/api/auth/register', {
        ...form,
        facility_id: form.facility_id ? Number(form.facility_id) : null,
      });
      setSuccess(`Created user ${form.email}.`);
      setShowForm(false);
      setForm({ full_name: '', email: '', password: '', role: 'Facility Manager', facility_id: '' });
      invalidateQueryCache('users');
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="font-serif text-3xl font-normal text-[#F8F8FA]">User &amp; Role Management</h1>
          <p className="text-sm text-[#B4B4BE]">RBAC access control for administrators and facility staff</p>
        </div>
        <Button onClick={() => setShowForm((v) => !v)}>
          <UserPlus className="w-4 h-4" />
          Add User
        </Button>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {success && <SuccessBanner message={success} onDismiss={() => setSuccess(null)} />}
      {usersQuery.isError && !error && !queryErrorDismissed && (
        <ErrorBanner message={getErrorMessage(usersQuery.error)} onDismiss={() => setQueryErrorDismissed(true)} />
      )}

      {showForm && (
        <Card className="p-5">
          <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="new-user-full-name" className="block text-xs font-semibold text-[#E4E4EA] mb-1">
                Full Name
              </label>
              <input
                id="new-user-full-name"
                required
                aria-label="Full Name" aria-invalid={false}
                placeholder="Full Name"
                value={form.full_name}
                onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                className="w-full px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
              />
            </div>
            <div>
              <label htmlFor="new-user-email" className="block text-xs font-semibold text-[#E4E4EA] mb-1">
                Email Address
              </label>
              <input
                id="new-user-email"
                required
                type="email"
                autoComplete="email"
                aria-label="Email Address" aria-invalid={false}
                placeholder="Email"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                className="w-full px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg"
              />
            </div>
            <div>
              <label htmlFor="new-user-password" className="block text-xs font-semibold text-[#E4E4EA] mb-1">
                Password
              </label>
              <input
                id="new-user-password"
                required
                type="password"
                autoComplete="new-password"
                minLength={minPasswordLength}
                aria-label="Password" aria-invalid={false}
                placeholder={`Password (min ${minPasswordLength} chars)`}
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
                className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg w-full"
              />
            </div>
            <div>
              <label htmlFor="new-user-role" className="block text-xs font-semibold text-[#E4E4EA] mb-1">
                User Role
              </label>
              <select
                id="new-user-role"
                aria-label="User Role" aria-invalid={false}
                value={form.role}
                onChange={(e) => setForm({ ...form, role: e.target.value })}
                className="px-3 py-2 text-sm border border-[#8E8E9A] rounded-lg bg-[#1B1B1F] w-full"
              >
                <option value="System Administrator">System Administrator</option>
                <option value="Network Administrator">Network Administrator</option>
                <option value="Facility Manager">Facility Manager</option>
                <option value="Procurement Officer">Procurement Officer</option>
              </select>
            </div>
            <div className="sm:col-span-2 flex gap-2">
              <Button type="submit">Create User</Button>
              <Button type="button" variant="outline" onClick={() => setShowForm(false)}>
                Cancel
              </Button>
            </div>
          </form>
        </Card>
      )}

      {usersQuery.isLoading ? (
        <LoadingSpinner label="Loading users..." />
      ) : (
        <Card className="overflow-hidden">
          <table className="w-full text-left border-collapse">
              <caption className="sr-only">Registered users</caption>
            <thead className="bg-[#23232A] border-b border-white/10 text-xs font-semibold text-[#B4B4BE] uppercase">
              <tr>
                <th scope="col" className="py-3 px-4">Name</th>
                <th scope="col" className="py-3 px-4">Email</th>
                <th scope="col" className="py-3 px-4">Role</th>
                <th scope="col" className="py-3 px-4">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/10 text-sm">
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="py-3 px-4 font-semibold text-[#F8F8FA]">{u.full_name}</td>
                  <td className="py-3 px-4 text-[#B4B4BE]">{u.email}</td>
                  <td className="py-3 px-4">
                    <Badge variant="navy">{u.role}</Badge>
                  </td>
                  <td className="py-3 px-4">
                    <Badge variant={u.is_active ? 'low' : 'neutral'}>
                      {u.is_active ? 'Active' : 'Inactive'}
                    </Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
};
