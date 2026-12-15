"""Stop both motors. Run by the service manager after the service exits for any reason."""
import gopigo3

gpg = gopigo3.GoPiGo3()
gpg.set_motor_dps(gpg.MOTOR_LEFT + gpg.MOTOR_RIGHT, 0)
