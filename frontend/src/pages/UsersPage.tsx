import React, { useCallback, useEffect, useState } from 'react';
import { UserPlus } from 'lucide-react';
import { api, getErrorMessage } from '../services/api';
import { Badge, Button, Card, ErrorBanner, LoadingSpinner, SuccessBanner } from '../components/UI';

interface UserRow {
  id: number;
  full_name: string;
  email: string;
  role: string;
  is_active: boolean;
}

export const UsersPage: React.FC = () => {
  const [users, setUsers] = useState<UserRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [form, setForm] = useState({
    full_name: '',
    email: '',
    password: '',
    role: 'Facility Manager',
    facility_id: '',
  });

  const loadUsers = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get('/api/users');
      setUsers(res.data);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadUsers();
  }, [loadUsers]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    try {
      await api.post('/api/auth/register', {
        ...form,
        facility_id: form.facility_id ? Number(form.facility_id) : null,
      });
      setSuccess(`Created user ${form.email}.`);
      setShowForm(false);
      setForm({ full_name: '', email: '', password: '', role: 'Facility Manager', facility_id: '' });
      loadUsers();
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">User &amp; Role Management</h1>
          <p className="text-sm text-slate-600">RBAC access control for administrators and facility staff</p>
        </div>
        <Button onClick={() => setShowForm((v) => !v)}>
          <UserPlus className="w-4 h-4" />
          Add User
        </Button>
      </div>

      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {success && <SuccessBanner message={success} onDismiss={() => setSuccess(null)} />}

      {showForm && (
        <Card className="p-5">
          <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <input
              required
              aria-label="Full Name"
              placeholder="Full Name"
              value={form.full_name}
              onChange={(e) => setForm({ ...form, full_name: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <input
              required
              type="email"
              autoComplete="email"
              aria-label="Email Address"
              placeholder="Email"
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <input
              required
              type="password"
              autoComplete="new-password"
              minLength={8}
              aria-label="Password"
              placeholder="Password (min 8 chars)"
              value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg"
            />
            <select
              aria-label="User Role"
              value={form.role}
              onChange={(e) => setForm({ ...form, role: e.target.value })}
              className="px-3 py-2 text-sm border border-slate-500 rounded-lg bg-white"
            >
              <option value="System Administrator">System Administrator</option>
              <option value="Network Administrator">Network Administrator</option>
              <option value="Facility Manager">Facility Manager</option>
              <option value="Procurement Officer">Procurement Officer</option>
            </select>
            <div className="sm:col-span-2 flex gap-2">
              <Button type="submit">Create User</Button>
              <Button type="button" variant="outline" onClick={() => setShowForm(false)}>
                Cancel
              </Button>
            </div>
          </form>
        </Card>
      )}

      {loading ? (
        <LoadingSpinner label="Loading users..." />
      ) : (
        <Card className="overflow-hidden">
          <table className="w-full text-left border-collapse">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold text-slate-600 uppercase">
              <tr>
                <th scope="col" className="py-3 px-4">Name</th>
                <th scope="col" className="py-3 px-4">Email</th>
                <th scope="col" className="py-3 px-4">Role</th>
                <th scope="col" className="py-3 px-4">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-sm">
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="py-3 px-4 font-semibold text-slate-900">{u.full_name}</td>
                  <td className="py-3 px-4 text-slate-600">{u.email}</td>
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
