#include <iostream>
#include <string>

using namespace std;

int main(){
    string name = "SM_Car";
    double scale = 1.0;

    cout << "Scene Validator v0.1\n";
    cout << "Object : " << name << "\n";

    if(scale <= 0){
        cout << "ERROR: Invalid sacle\n";
    }else {
        cout << "PASS: Valid scale\n";
    }

    return 0;
}