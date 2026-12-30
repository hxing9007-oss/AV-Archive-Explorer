module.exports = {
  content: ['./templates/**/*.html', './static/app.js'],
  theme: {
    extend: {
      colors: {
        ink: '#17211f', paper: '#f7f8f4', muted: '#737d77',
        accent: '#c9ef79', forest: '#35654c', line: '#e4e7de'
      },
      fontFamily: { sans: ['Inter', 'Segoe UI', 'Microsoft YaHei', 'sans-serif'] }
    }
  },
  plugins: []
};
