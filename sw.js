// Notifications de CardRise : affiche le message reçu et ouvre l'application au toucher
self.addEventListener('push', e => {
  let m = {titre: 'CardRise', texte: ''};
  try { m = e.data.json(); } catch (x) {}
  e.waitUntil(self.registration.showNotification(m.titre, {body: m.texte, icon: 'icone.png'}));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  e.waitUntil(clients.matchAll({type: 'window'}).then(f => f.length ? f[0].focus() : clients.openWindow('./')));
});
