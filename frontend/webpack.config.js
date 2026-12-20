const path = require('path');
const MiniCssExtractPlugin = require('mini-css-extract-plugin');
const HtmlWebpackPlugin = require('html-webpack-plugin');

module.exports = (_env, { mode }) => ({
    context: path.resolve(__dirname),
    entry: './client/App.tsx',
    devtool: mode === 'development' ? 'inline-source-map' : false,
    output: {
        path: path.join(__dirname, 'dist'),
        filename: 'bundle.[fullhash].js',
        clean: true,
        pathinfo: true,
        publicPath: '/'
    },
    plugins: [
        new HtmlWebpackPlugin({
            template: path.join('client', 'public', 'index.html'), // path.join(__dirname, 'client', 'public', 'index.html'),
            filename: 'index.html',
            inject: 'body',
            scriptLoading: 'module',
        }),
        // new webpack.ProvidePlugin({
        //     React: 'react',
        // }),
        new MiniCssExtractPlugin(),
    ],
    module: {
        rules: [
            {
                test: /.(js|jsx)$/,
                exclude: /node_modules/,
                use: {
                    loader: 'babel-loader',
                },
            },
            {
                test: /\.(ts|tsx)$/,
                exclude: /node_modules/,
                use: {
                    loader: 'ts-loader',
                    options: {
                        configFile: 'tsconfig.build.json',
                        onlyCompileBundledFiles: true,
                    },
                },
            },
            {
                test: /\.(css)$/,
                exclude: /node_modules/,
                use: [MiniCssExtractPlugin.loader, 'css-loader'],
            },
            {
                test: /\.(png|svg|jpe?g|gif)$/i,
                exclude: /node_modules/,
                use: ['file-loader'],
            },
        ],
    },
    resolve: {
        extensions: ['.tsx', '.ts', '.js'],
    },
    devServer: {
        host: 'localhost',
        port: 3000,
        hot: true,
        historyApiFallback: true,
        client: {
            webSocketURL: 'auto://0.0.0.0:0/ws',
        },
        static: [
            { directory: path.join(__dirname, 'public'), publicPath: '/public' },
            { directory: path.join(__dirname, 'public', 'assets'), publicPath: '/assets' },
        ],
    },
});
