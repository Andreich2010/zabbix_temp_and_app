module.exports = {
  ZABBIX_SOURCES: {
    primary: {
      url: process.env.ZABBIX_PRIMARY_API_URL,
      token: process.env.ZABBIX_PRIMARY_API_TOKEN,
      rejectUnauthorized:
        String(process.env.ZABBIX_PRIMARY_REJECT_UNAUTHORIZED || 'true').toLowerCase() === 'true'
    },
    secondary: {
      url: process.env.ZABBIX_SECONDARY_API_URL,
      token: process.env.ZABBIX_SECONDARY_API_TOKEN,
      rejectUnauthorized:
        String(process.env.ZABBIX_SECONDARY_REJECT_UNAUTHORIZED || 'true').toLowerCase() === 'true'
    }
  },

  // Replace the item IDs with IDs from your Zabbix installation.
  COMMANDS: {
    '/temperature': {
      source: 'primary',
      title: 'Server room temperature: MIN/MAX/AVG',
      yTitle: 'Temperature, °C',
      mode: 'aggregate',
      hours: 24,
      itemids: ['12345', '12346', '12347']
    },
    '/temperature-all': {
      source: 'primary',
      title: 'Server room temperature',
      yTitle: 'Temperature, °C',
      mode: 'lines',
      hours: 24,
      itemids: ['12345', '12346', '12347']
    },
    '/traffic': {
      source: 'secondary',
      title: 'Network traffic',
      yTitle: 'Speed, Mbps',
      mode: 'lines',
      hours: 24,
      itemids: ['22345', '22346']
    }
  },

  MENU_BUTTONS: [
    [{ command: '/temperature', label: 'Temperature average', opts: { h_size: 1 } }],
    [{ command: '/temperature-all', label: 'Temperature sensors', opts: { h_size: 1 } }],
    [{ command: '/traffic', label: 'Network traffic', opts: { h_size: 1 } }],
    [{ command: '/condhelp', label: 'Help', opts: { h_size: 1 } }]
  ],

  HELP_TEXT:
    'Available commands:\n' +
    '/temperature - aggregated temperature chart\n' +
    '/temperature-all - chart with all temperature sensors\n' +
    '/traffic - network traffic chart\n' +
    '/menu - show command buttons'
};

