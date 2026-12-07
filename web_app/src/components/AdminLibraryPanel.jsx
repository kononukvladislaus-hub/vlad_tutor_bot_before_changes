import { useState } from 'react';
import AdminTaskManager from './AdminTaskManager';
import GroupsManager from './GroupsManager';
import TemplatesLibrary from './TemplatesLibrary';

export default function AdminLibraryPanel({ telegramId, onAssignmentsChanged }) {
  const [groups, setGroups] = useState([]);

  return (
    <div className="space-y-4">
      <GroupsManager telegramId={telegramId} onGroupsChange={setGroups} />
      <TemplatesLibrary
        telegramId={telegramId}
        groups={groups}
        onAssigned={onAssignmentsChanged}
      />
      <AdminTaskManager telegramId={telegramId} />
    </div>
  );
}
